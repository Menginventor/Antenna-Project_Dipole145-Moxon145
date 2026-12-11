"""
Automated 4nec2 (NEC-2 double precision) 2D parameter sweep for the
E26BYK 3/8" (9.525 mm OD) Aluminum Tube Bent-Tip Dipole (Moxon Driven Element)
in Free Space across both Total Wire Length (L) and Bent Ratio (2B / L).

Geometry (symmetric C-shape in X-Z plane, vertical polarization along Z):
  - Total wire length L : 880 mm to 1120 mm (step 4 mm -> 61 lengths)
  - Bending ratio 2B/L  : 0.0% to 90.0% (step 1.0% -> 91 bend percentages)
  - Center straight A   : A = L * (1 - bend_pct / 100), along Z from -A/2 to +A/2
  - Each 90-deg tip B   : B = (L - A) / 2 = L * (bend_pct / 200), bent toward +X at Z = +A/2 and -A/2
  - Frequency sweep f   : 122.0 MHz to 172.0 MHz (step 0.5 MHz -> 101 frequencies)
  - Total 2D grid       : 61 x 91 = 5,551 geometries (560,651 NEC-2 points)

Every (L, bend_pct) entry executes its exact standalone NEC-2 deck through
`nec2dxs1K5.exe`, tracks both the zero-reactance resonant frequency (f_res)
and lowest-VSWR frequency (f_min_swr), and stores `nec_code` alongside the
simulated R(f) and X(f) arrays inside the JSON lookup table.

Outputs:
  - data/bent_dipole145_freespace_lut.json : Canonical 2D JSON lookup table with embedded NEC code
  - data/bent_dipole145_freespace_lut.js   : Offline file:// script wrapper mirroring the JSON LUT
"""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

NEC_EXE = Path(r"C:\4nec2\exe\nec2dxs1K5.exe")

# Physical parameters: 3/8 inch (9.525 mm OD) aluminum tube
TUBE_OD_MM = 9.525
TUBE_RADIUS_M = (TUBE_OD_MM / 2.0) * 1e-3  # 0.0047625 m
ALUMINUM_CONDUCTIVITY = 37700000           # S/m (4nec2 Alumin. standard)
TARGET_TOTAL_SEGMENTS = 41                 # ~21-27 mm/seg (~4.5-5.7 * radius)
Z0_OHM = 50.0

# 2D Sweep ranges
L_MIN_MM = 880
L_MAX_MM = 1120
L_STEP_MM = 4                              # 61 lengths (includes 960, 968, 1000, 1028 mm)

BEND_MIN_PCT = 0.0
BEND_MAX_PCT = 90.0
BEND_STEP_PCT = 1.0                        # 91 bends (0%..90%)

F_START_MHZ = 122.0
F_END_MHZ = 172.0
F_STEP_MHZ = 0.5
NUM_FREQS = int(round((F_END_MHZ - F_START_MHZ) / F_STEP_MHZ)) + 1  # 101

FLOAT_SCI_RE = re.compile(r"[+-]?\d\.\d+E[+-]\d+")
FREQ_RE = re.compile(r"FREQUENCY=\s*([+-]?\d\.\d+E[+-]\d+)\s*MHZ")


def compute_swr(r: float, x: float, z0: float = Z0_OHM) -> float:
    """Compute VSWR relative to z0 (default 50 Ohms)."""
    if r <= 0.0:
        return 999.0
    num = math.hypot(r - z0, x)
    den = math.hypot(r + z0, x)
    gamma = num / den if den > 0 else 1.0
    if gamma >= 0.998:
        return 999.0
    return (1.0 + gamma) / (1.0 - gamma)


def compute_geometry(length_mm: int, bend_pct: float) -> dict[str, float | int]:
    """Compute dimensions and NEC-2 segment counts for (length_mm, bend_pct)."""
    l_m = length_mm * 1e-3
    target_seg_len_m = l_m / TARGET_TOTAL_SEGMENTS
    two_b_m = l_m * (bend_pct / 100.0)
    b_m = two_b_m / 2.0
    a_m = l_m - two_b_m

    n_center = max(3, int(round(a_m / target_seg_len_m)))
    if n_center % 2 == 0:
        n_center += 1
    feed_seg = (n_center + 1) // 2

    if b_m > 1e-7:
        n_tip = max(1, int(round(b_m / target_seg_len_m)))
    else:
        n_tip = 0

    return {
        "length_mm": int(length_mm),
        "bend_pct": round(bend_pct, 4),
        "a_m": a_m,
        "b_m": b_m,
        "a_mm": round(a_m * 1000.0, 3),
        "b_mm": round(b_m * 1000.0, 3),
        "two_b_mm": round(two_b_m * 1000.0, 3),
        "n_center": n_center,
        "n_tip": n_tip,
        "feed_seg": feed_seg,
    }


def build_nec_deck(length_mm: int, bend_pct: float) -> tuple[dict[str, float | int], str]:
    """Build the exact 4nec2-runnable NEC-2 deck executed by the solver and stored in JSON."""
    g = compute_geometry(length_mm, bend_pct)
    half_a = float(g["a_m"]) / 2.0
    b_m = float(g["b_m"])
    n_center = int(g["n_center"])
    n_tip = int(g["n_tip"])
    feed_seg = int(g["feed_seg"])

    lines = [
        "CM E26BYK 145 MHz Bent-Tip Dipole (Moxon Driven) - Free Space",
        'CM Conductor: 3/8 inch (9.525 mm OD) Aluminum Tube (sigma = 3.77e7 S/m)',
        f"CM Total L = {length_mm} mm | Bend 2B/L = {bend_pct:.1f}% (A = {float(g['a_mm']):.2f} mm, B = {float(g['b_mm']):.2f} mm)",
        "CE",
        f"GW 1 {n_center} 0 0 {-half_a:.7f} 0 0 {half_a:.7f} {TUBE_RADIUS_M:.7f}",
    ]
    if n_tip > 0:
        lines.append(
            f"GW 2 {n_tip} 0 0 {half_a:.7f} {b_m:.7f} 0 {half_a:.7f} {TUBE_RADIUS_M:.7f}"
        )
        lines.append(
            f"GW 3 {n_tip} 0 0 {-half_a:.7f} {b_m:.7f} 0 {-half_a:.7f} {TUBE_RADIUS_M:.7f}"
        )

    lines.extend([
        "GE 0",
        "GN -1",
        f"LD 5 0 0 0 {ALUMINUM_CONDUCTIVITY}",
        "EK",
        f"EX 0 1 {feed_seg} 0 1 0",
        f"FR 0 {NUM_FREQS} 0 0 {F_START_MHZ:.2f} {F_STEP_MHZ:.2f}",
        "XQ",
        "EN",
    ])
    return g, "\n".join(lines)


def parse_nec_output(text: str) -> list[tuple[float, float, float]]:
    """Parse (freq_mhz, R_ohm, X_ohm) from NEC-2 output."""
    results: list[tuple[float, float, float]] = []
    lines = text.splitlines()
    n = len(lines)
    current_freq: float | None = None
    i = 0
    while i < n:
        line = lines[i]
        if "FREQUENCY=" in line:
            m = FREQ_RE.search(line)
            if m:
                current_freq = float(m.group(1))
        elif "ANTENNA INPUT PARAMETERS" in line and current_freq is not None:
            for j in range(i + 1, min(i + 8, n)):
                nums = FLOAT_SCI_RE.findall(lines[j])
                if len(nums) >= 6:
                    r_ohm = float(nums[4])
                    x_ohm = float(nums[5])
                    results.append((round(current_freq, 4), r_ohm, x_ohm))
                    i = j
                    break
        i += 1
    return results


def extract_tracking_metrics(rows: list[tuple[float, float, float]]) -> dict[str, float | None]:
    """Compute sub-step interpolated resonant frequency (X=0) and min-VSWR frequency."""
    f_res: float | None = None
    r_res: float | None = None
    for k in range(len(rows) - 1):
        f1, r1, x1 = rows[k]
        f2, r2, x2 = rows[k + 1]
        if x1 <= 0.0 <= x2:
            t = -x1 / (x2 - x1) if abs(x2 - x1) > 1e-9 else 0.0
            r_cand = r1 + t * (r2 - r1)
            if r_cand < 250.0:
                f_res = round(f1 + t * (f2 - f1), 4)
                r_res = round(r_cand, 3)
                break

    swrs = [compute_swr(r, x) for _, r, x in rows]
    best_i = min(range(len(swrs)), key=lambda idx: swrs[idx])
    f_min_swr = rows[best_i][0]
    min_swr = swrs[best_i]
    if 0 < best_i < len(swrs) - 1:
        y1, y2, y3 = swrs[best_i - 1], swrs[best_i], swrs[best_i + 1]
        denom = y1 - 2.0 * y2 + y3
        if abs(denom) > 1e-9:
            d = 0.5 * (y1 - y3) / denom
            if abs(d) <= 1.0:
                f_min_swr = rows[best_i][0] + d * F_STEP_MHZ
                min_swr = y2 - 0.25 * (y1 - y3) * d

    return {
        "f_res_mhz": f_res,
        "r_res_ohm": r_res,
        "f_min_swr_mhz": round(f_min_swr, 4),
        "min_swr": round(min_swr, 4),
    }


def simulate_one_point(
    li: int, bi: int, length_mm: int, bend_pct: float, work_root: Path
) -> tuple[int, int, dict[str, float | int], str, list[tuple[float, float, float]], dict[str, float | None]]:
    """Run nec2dxs1K5.exe on one (length_mm, bend_pct) configuration."""
    work_dir = work_root / f"l{li:02d}_b{bi:02d}"
    work_dir.mkdir(parents=True, exist_ok=True)
    in_name = "in.nec"
    out_name = "out.txt"
    in_path = work_dir / in_name
    out_path = work_dir / out_name

    geom, nec_code = build_nec_deck(length_mm, bend_pct)
    in_path.write_text(nec_code + "\n", encoding="ascii")

    proc = subprocess.run(
        [str(NEC_EXE)],
        input=f"{in_name}\n{out_name}\n",
        text=True,
        cwd=str(work_dir),
        capture_output=True,
        timeout=30,
        check=True,
    )
    if not out_path.exists():
        raise RuntimeError(
            f"NEC output missing for L={length_mm}mm bend={bend_pct:.1f}%: {proc.stdout} {proc.stderr}"
        )

    out_text = out_path.read_text(encoding="ascii", errors="replace")
    parsed = parse_nec_output(out_text)
    if len(parsed) != NUM_FREQS:
        raise RuntimeError(
            f"Expected {NUM_FREQS} frequency points for L={length_mm}mm bend={bend_pct:.1f}%, got {len(parsed)}"
        )

    in_path.unlink(missing_ok=True)
    out_path.unlink(missing_ok=True)
    metrics = extract_tracking_metrics(parsed)
    return li, bi, geom, nec_code, parsed, metrics


def write_formatted_json_lut(json_path: Path, js_path: Path, var_name: str, payload: dict) -> None:
    """Write readable line-per-entry 2D JSON LUT plus offline file:// JS wrapper."""
    lines = ["{"]
    lines.append(f'  "meta": {json.dumps(payload["meta"], indent=4).replace(chr(10), chr(10) + "  ")},')
    lines.append(f'  "lengths_mm": {json.dumps(payload["lengths_mm"])},')
    lines.append(f'  "bends_pct": {json.dumps(payload["bends_pct"])},')
    lines.append(f'  "freqs_mhz": {json.dumps(payload["freqs_mhz"])},')
    lines.append('  "entries": [')
    entries = payload["entries"]
    for idx_e, entry in enumerate(entries):
        comma = "," if idx_e < len(entries) - 1 else ""
        lines.append("    " + json.dumps(entry, separators=(",", ":")) + comma)
    lines.append("  ]")
    lines.append("}\n")
    json_path.write_text("\n".join(lines), encoding="utf-8")

    compact_json = json.dumps(payload, separators=(",", ":"))
    js_content = (
        f"// Auto-generated 2D JSON LUT mirror for offline file:// loading (source: {json_path.name})\n"
        f"window.{var_name} = {compact_json};\n"
    )
    js_path.write_text(js_content, encoding="utf-8")


def main() -> None:
    if not NEC_EXE.exists():
        raise FileNotFoundError(f"4nec2 solver not found at {NEC_EXE}")

    repo_root = Path(__file__).resolve().parent.parent
    data_dir = repo_root / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    lengths_mm = list(range(L_MIN_MM, L_MAX_MM + 1, L_STEP_MM))
    num_bends = int(round((BEND_MAX_PCT - BEND_MIN_PCT) / BEND_STEP_PCT)) + 1
    bends_pct = [round(BEND_MIN_PCT + i * BEND_STEP_PCT, 4) for i in range(num_bends)]
    freqs_mhz = [round(F_START_MHZ + i * F_STEP_MHZ, 4) for i in range(NUM_FREQS)]

    total_geoms = len(lengths_mm) * len(bends_pct)
    print(f"4nec2 Engine : {NEC_EXE}")
    print(f"Tube Spec    : 3/8\" ({TUBE_OD_MM} mm OD) Aluminum (sigma={ALUMINUM_CONDUCTIVITY} S/m)")
    print(f"Length Sweep : {L_MIN_MM}..{L_MAX_MM} mm (step {L_STEP_MM} mm -> {len(lengths_mm)} lengths)")
    print(f"Bend Sweep   : {BEND_MIN_PCT}..{BEND_MAX_PCT}% (step {BEND_STEP_PCT}% -> {len(bends_pct)} bends)")
    print(f"Freq Sweep   : {F_START_MHZ}..{F_END_MHZ} MHz (step {F_STEP_MHZ} MHz -> {len(freqs_mhz)} freqs)")
    print(f"Total Grid   : {total_geoms:,} geometries x {len(freqs_mhz)} freqs = {total_geoms * len(freqs_mhz):,} NEC-2 points")

    t0 = time.perf_counter()
    results_grid: dict[tuple[int, int], tuple[dict[str, float | int], str, list[tuple[float, float, float]], dict[str, float | None]]] = {}

    with tempfile.TemporaryDirectory(prefix="nec2_bent2d_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        max_workers = min(16, (os.cpu_count() or 4))
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [
                pool.submit(simulate_one_point, li, bi, L, bp, tmp_path)
                for li, L in enumerate(lengths_mm)
                for bi, bp in enumerate(bends_pct)
            ]
            done_count = 0
            for fut in as_completed(futures):
                li, bi, geom, nec_code, rows, metrics = fut.result()
                results_grid[(li, bi)] = (geom, nec_code, rows, metrics)
                done_count += 1
                if done_count % 500 == 0 or done_count == total_geoms:
                    elapsed = time.perf_counter() - t0
                    print(f"  Completed {done_count:4d}/{total_geoms} geometries ({elapsed:.1f}s)")

    entries = []
    missing_fres = 0
    for li in range(len(lengths_mm)):
        for bi in range(len(bends_pct)):
            g, nec_code, rows, metrics = results_grid[(li, bi)]
            if metrics["f_res_mhz"] is None:
                missing_fres += 1
            entries.append({
                "length_mm": int(g["length_mm"]),
                "bend_pct": float(g["bend_pct"]),
                "a_mm": float(g["a_mm"]),
                "b_mm": float(g["b_mm"]),
                "two_b_mm": float(g["two_b_mm"]),
                "n_center": int(g["n_center"]),
                "n_tip": int(g["n_tip"]),
                "feed_seg": int(g["feed_seg"]),
                "f_res_mhz": metrics["f_res_mhz"],
                "r_res_ohm": metrics["r_res_ohm"],
                "f_min_swr_mhz": metrics["f_min_swr_mhz"],
                "min_swr": metrics["min_swr"],
                "nec_code": nec_code,
                "r_x100": [int(round(r_ohm * 100)) for _, r_ohm, _ in rows],
                "x_x100": [int(round(x_ohm * 100)) for _, _, x_ohm in rows],
            })

    payload = {
        "meta": {
            "schema": "nec2-json-lut-2d-v1",
            "title": "E26BYK Bent-Tip Dipole / Moxon Driven Element (2D L x Bend% Sweep, Free Space)",
            "solver": "4nec2 nec2dxs1K5 (NEC-2 Double Precision, Method of Moments)",
            "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "tube_material": "Aluminum (sigma = 3.77e7 S/m)",
            "tube_od_inch": "3/8",
            "tube_od_mm": TUBE_OD_MM,
            "tube_radius_mm": TUBE_OD_MM / 2.0,
            "tube_radius_m": TUBE_RADIUS_M,
            "conductivity_s_m": ALUMINUM_CONDUCTIVITY,
            "environment": "Free Space (GN -1, Extended Thin-Wire Kernel EK)",
            "target_total_segments": TARGET_TOTAL_SEGMENTS,
            "z0_ohm": Z0_OHM,
            "scale": 100,
        },
        "lengths_mm": lengths_mm,
        "bends_pct": bends_pct,
        "freqs_mhz": freqs_mhz,
        "entries": entries,
    }

    json_path = data_dir / "bent_dipole145_freespace_lut.json"
    js_path = data_dir / "bent_dipole145_freespace_lut.js"
    write_formatted_json_lut(json_path, js_path, "BENT_DIPOLE145_FREESPACE_LUT", payload)

    total_time = time.perf_counter() - t0
    print(f"\nDone in {total_time:.2f}s! (missing f_res = {missing_fres})")
    print(f"JSON Lookup Table : {json_path} ({json_path.stat().st_size / (1024 * 1024):.2f} MB)")
    print(f"JS Offline Mirror : {js_path} ({js_path.stat().st_size / (1024 * 1024):.2f} MB)")


if __name__ == "__main__":
    main()
