"""
Automated 4nec2 (NEC-2 double precision) parameter sweep for the
E26BYK 3/8" (9.525 mm OD) Aluminum Tube Bent-Tip Dipole (Moxon Driven Element)
in Free Space with constant total wire length L = A + 2*B = 961.0 mm.

Every simulated bend percentage builds a complete, standalone 4nec2-compatible
NEC-2 deck, executes that exact NEC deck through `nec2dxs1K5.exe`, and stores
the literal `nec_code` alongside the simulated R(f) and X(f) arrays inside a
JSON lookup table.

Sweeps:
  - Total bend (2B / L) : 0.0% to 50.0% (step 0.5% -> 101 configurations)
  - Frequency f         : 134.0 MHz to 157.0 MHz (step 0.25 MHz -> 93 frequencies)
  - Total NEC-2 points  : 9,393 points

Outputs:
  - data/bent_dipole145_freespace_lut.json : Canonical JSON lookup table with embedded NEC code
  - data/bent_dipole145_freespace_lut.js   : Offline file:// script wrapper mirroring the JSON LUT
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

NEC_EXE = Path(r"C:\4nec2\exe\nec2dxs1K5.exe")

# Physical parameters: 3/8 inch (9.525 mm OD) aluminum tube, constant total length L = 961 mm
TUBE_OD_MM = 9.525
TUBE_RADIUS_M = (TUBE_OD_MM / 2.0) * 1e-3  # 0.0047625 m
ALUMINUM_CONDUCTIVITY = 37700000           # S/m (4nec2 Alumin. standard)
TOTAL_LENGTH_MM = 961.0
TOTAL_LENGTH_M = TOTAL_LENGTH_MM * 1e-3
TARGET_TOTAL_SEGMENTS = 41                 # ~23.44 mm/seg (~4.9 * radius) for smooth convergence
TARGET_SEG_LEN_M = TOTAL_LENGTH_M / TARGET_TOTAL_SEGMENTS
Z0_OHM = 50.0

# Sweep ranges
BEND_MIN_PCT = 0.0
BEND_MAX_PCT = 50.0
BEND_STEP_PCT = 0.5
NUM_BENDS = int(round((BEND_MAX_PCT - BEND_MIN_PCT) / BEND_STEP_PCT)) + 1  # 101

F_START_MHZ = 134.0
F_END_MHZ = 157.0
F_STEP_MHZ = 0.25
NUM_FREQS = int(round((F_END_MHZ - F_START_MHZ) / F_STEP_MHZ)) + 1  # 93

FLOAT_SCI_RE = re.compile(r"[+-]?\d\.\d+E[+-]\d+")
FREQ_RE = re.compile(r"FREQUENCY=\s*([+-]?\d\.\d+E[+-]\d+)\s*MHZ")


def compute_geometry(bend_pct: float) -> dict[str, float | int]:
    """Compute dimensions and NEC-2 segment counts for a given bend percentage (2B/L * 100)."""
    two_b_m = TOTAL_LENGTH_M * (bend_pct / 100.0)
    b_m = two_b_m / 2.0
    a_m = TOTAL_LENGTH_M - two_b_m

    n_center = max(3, int(round(a_m / TARGET_SEG_LEN_M)))
    if n_center % 2 == 0:
        n_center += 1
    feed_seg = (n_center + 1) // 2

    if b_m > 1e-7:
        n_tip = max(1, int(round(b_m / TARGET_SEG_LEN_M)))
    else:
        n_tip = 0

    return {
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


def build_nec_deck(bend_pct: float) -> tuple[dict[str, float | int], str]:
    """Build the exact 4nec2-runnable NEC-2 deck executed by the solver and stored in JSON."""
    g = compute_geometry(bend_pct)
    half_a = float(g["a_m"]) / 2.0
    b_m = float(g["b_m"])
    n_center = int(g["n_center"])
    n_tip = int(g["n_tip"])
    feed_seg = int(g["feed_seg"])

    lines = [
        f"CM E26BYK 145 MHz Bent-Tip Dipole (Moxon Driven) - Free Space",
        f"CM Conductor: 3/8 inch (9.525 mm OD) Aluminum Tube (sigma = 3.77e7 S/m)",
        f"CM Constant L = {TOTAL_LENGTH_MM:.1f} mm | Bend 2B/L = {bend_pct:.1f}% (A = {float(g['a_mm']):.2f} mm, B = {float(g['b_mm']):.2f} mm)",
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


def simulate_one_bend(
    bend_idx: int, bend_pct: float, work_root: Path
) -> tuple[int, dict[str, float | int], str, list[tuple[float, float, float]]]:
    """Run nec2dxs1K5.exe on the exact stored NEC deck string."""
    work_dir = work_root / f"b{bend_idx:03d}"
    work_dir.mkdir(parents=True, exist_ok=True)
    in_name = "in.nec"
    out_name = "out.txt"
    in_path = work_dir / in_name
    out_path = work_dir / out_name

    geom, nec_code = build_nec_deck(bend_pct)
    in_path.write_text(nec_code + "\n", encoding="ascii")
    stdin_payload = f"{in_name}\n{out_name}\n"

    proc = subprocess.run(
        [str(NEC_EXE)],
        input=stdin_payload,
        text=True,
        cwd=str(work_dir),
        capture_output=True,
        timeout=30,
        check=True,
    )
    if not out_path.exists():
        raise RuntimeError(
            f"NEC output missing for bend={bend_pct:.2f}%: {proc.stdout} {proc.stderr}"
        )

    out_text = out_path.read_text(encoding="ascii", errors="replace")
    parsed = parse_nec_output(out_text)
    if len(parsed) != NUM_FREQS:
        raise RuntimeError(
            f"Expected {NUM_FREQS} frequency points for bend={bend_pct:.2f}%, got {len(parsed)}"
        )

    in_path.unlink(missing_ok=True)
    out_path.unlink(missing_ok=True)
    return bend_idx, geom, nec_code, parsed


def write_formatted_json_lut(json_path: Path, js_path: Path, var_name: str, payload: dict) -> None:
    """Write readable line-per-entry JSON LUT plus offline file:// JS wrapper."""
    lines = ["{"]
    lines.append(f'  "meta": {json.dumps(payload["meta"], indent=4).replace(chr(10), chr(10) + "  ")},')
    lines.append(f'  "freqs_mhz": {json.dumps(payload["freqs_mhz"])},')
    lines.append('  "entries": [')
    entries = payload["entries"]
    for idx_e, entry in enumerate(entries):
        comma = "," if idx_e < len(entries) - 1 else ""
        lines.append("    " + json.dumps(entry, separators=(",", ":")) + comma)
    lines.append("  ]")
    lines.append("}\n")
    json_text = "\n".join(lines)
    json_path.write_text(json_text, encoding="utf-8")

    compact_json = json.dumps(payload, separators=(",", ":"))
    js_content = (
        f"// Auto-generated JSON LUT mirror for offline file:// loading (source: {json_path.name})\n"
        f"window.{var_name} = {compact_json};\n"
    )
    js_path.write_text(js_content, encoding="utf-8")


def main() -> None:
    if not NEC_EXE.exists():
        raise FileNotFoundError(f"4nec2 solver not found at {NEC_EXE}")

    repo_root = Path(__file__).resolve().parent.parent
    data_dir = repo_root / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    bends_pct = [round(BEND_MIN_PCT + i * BEND_STEP_PCT, 4) for i in range(NUM_BENDS)]
    freqs_mhz = [round(F_START_MHZ + i * F_STEP_MHZ, 4) for i in range(NUM_FREQS)]

    print(f"4nec2 Engine : {NEC_EXE}")
    print(f"Tube Spec    : 3/8\" ({TUBE_OD_MM} mm OD) Aluminum (sigma={ALUMINUM_CONDUCTIVITY} S/m)")
    print(f"Constant L   : {TOTAL_LENGTH_MM:.1f} mm (A + 2*B = const)")
    print(f"Bend Sweep   : {BEND_MIN_PCT}..{BEND_MAX_PCT}% (step {BEND_STEP_PCT}% -> {len(bends_pct)} bends)")
    print(f"Freq Sweep   : {F_START_MHZ}..{F_END_MHZ} MHz (step {F_STEP_MHZ} MHz -> {len(freqs_mhz)} freqs)")
    print(f"Total Grid   : {len(bends_pct) * len(freqs_mhz):,} simulation points")

    t0 = time.perf_counter()
    sim_by_idx: dict[int, tuple[dict[str, float | int], str, list[tuple[float, float, float]]]] = {}

    with tempfile.TemporaryDirectory(prefix="nec2_bent_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        max_workers = min(16, (os.cpu_count() or 4))
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {
                pool.submit(simulate_one_bend, bi, bp, tmp_path): bi
                for bi, bp in enumerate(bends_pct)
            }
            done_count = 0
            for fut in as_completed(futures):
                bi, geom, nec_code, rows = fut.result()
                sim_by_idx[bi] = (geom, nec_code, rows)
                done_count += 1
                if done_count % 25 == 0 or done_count == len(bends_pct):
                    elapsed = time.perf_counter() - t0
                    print(f"  Completed {done_count:3d}/{len(bends_pct)} bends ({elapsed:.2f}s)")

    entries = []
    for bi in range(len(bends_pct)):
        g, nec_code, rows = sim_by_idx[bi]
        entries.append({
            "bend_pct": float(g["bend_pct"]),
            "a_mm": float(g["a_mm"]),
            "b_mm": float(g["b_mm"]),
            "two_b_mm": float(g["two_b_mm"]),
            "n_center": int(g["n_center"]),
            "n_tip": int(g["n_tip"]),
            "feed_seg": int(g["feed_seg"]),
            "nec_code": nec_code,
            "r_x100": [int(round(r_ohm * 100)) for _, r_ohm, _ in rows],
            "x_x100": [int(round(x_ohm * 100)) for _, _, x_ohm in rows],
        })

    payload = {
        "meta": {
            "schema": "nec2-json-lut-v2",
            "title": "E26BYK Bent-Tip Dipole / Moxon Driven Element (Free Space)",
            "solver": "4nec2 nec2dxs1K5 (NEC-2 Double Precision, Method of Moments)",
            "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "tube_material": "Aluminum (sigma = 3.77e7 S/m)",
            "tube_od_inch": "3/8",
            "tube_od_mm": TUBE_OD_MM,
            "tube_radius_mm": TUBE_OD_MM / 2.0,
            "tube_radius_m": TUBE_RADIUS_M,
            "conductivity_s_m": ALUMINUM_CONDUCTIVITY,
            "total_length_mm": TOTAL_LENGTH_MM,
            "environment": "Free Space (GN -1, Extended Thin-Wire Kernel EK)",
            "target_total_segments": TARGET_TOTAL_SEGMENTS,
            "z0_ohm": Z0_OHM,
            "scale": 100,
        },
        "freqs_mhz": freqs_mhz,
        "entries": entries,
    }

    json_path = data_dir / "bent_dipole145_freespace_lut.json"
    js_path = data_dir / "bent_dipole145_freespace_lut.js"
    write_formatted_json_lut(json_path, js_path, "BENT_DIPOLE145_FREESPACE_LUT", payload)

    total_time = time.perf_counter() - t0
    print(f"\nDone in {total_time:.2f}s!")
    print(f"JSON Lookup Table : {json_path} ({json_path.stat().st_size / 1024:.1f} KB)")
    print(f"JS Offline Mirror : {js_path} ({js_path.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
