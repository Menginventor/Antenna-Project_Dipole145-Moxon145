"""
Automated 4nec2 (NEC-2 double precision) 3D parameter sweep for the
E26BYK 3/8" (9.525 mm OD) Aluminum Tube 2-Element Parasitic Dipole
(1 Driven Dipole + 1 Passive Element) in Free Space.

Geometry (vertical polarization along Z, element spacing along +X):
  - Driven element L1  : 860 mm to 1060 mm (step 20 mm -> 11 lengths), GW 1 at X = 0 (21 segs, feed seg 11)
  - Passive element L2 : 820 mm to 1100 mm (step 20 mm -> 15 lengths), GW 2 at X = +D (21 segs, passive)
  - Element spacing D  : 100 mm to 600 mm (step 25 mm -> 21 spacings)
  - Frequency sweep f  : 130.0 MHz to 164.0 MHz (step 1.0 MHz -> 35 frequencies)
  - H-plane pattern    : theta = 90 deg, phi = 0..180 deg (step 10 deg -> 19 angles; symmetric 0..360 deg)
  - Total 3D grid      : 11 x 15 x 21 = 3,465 geometries (121,275 NEC-2 frequency points)

For every (L1, L2, D) geometry, executes its exact standalone NEC-2 deck through
`nec2dxs1K5.exe` and extracts:
  - Feedpoint impedance R(f), X(f), resonant frequency f_res (X=0), R_res, min VSWR
  - Center-segment currents for both elements: |I1(f)|, angle(I1(f)), |I2(f)|, angle(I2(f))
  - H-plane radiation pattern Gain(f, phi) in dBi for phi = 0, 10, ..., 180 deg
  - Exact `nec_code` deck stored in the JSON lookup table

Outputs:
  - data/two_elem_dipole145_freespace_lut.json : Canonical 3D JSON LUT
  - data/two_elem_dipole145_freespace_lut.js   : Offline file:// JS wrapper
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
NUM_SEGMENTS = 21                          # Odd segment count per element
FEED_SEGMENT = (NUM_SEGMENTS + 1) // 2     # Segment 11 (center of GW 1)
PASSIVE_CENTER_SEG = NUM_SEGMENTS + FEED_SEGMENT  # Global segment 32 (center of GW 2)
Z0_OHM = 50.0

# 3D Sweep ranges
L1_MIN_MM = 860
L1_MAX_MM = 1060
L1_STEP_MM = 20                            # 11 lengths

L2_MIN_MM = 820
L2_MAX_MM = 1100
L2_STEP_MM = 20                            # 15 lengths

D_MIN_MM = 100
D_MAX_MM = 600
D_STEP_MM = 25                             # 21 spacings

F_START_MHZ = 130.0
F_END_MHZ = 164.0
F_STEP_MHZ = 1.0
NUM_FREQS = int(round((F_END_MHZ - F_START_MHZ) / F_STEP_MHZ)) + 1  # 35

PHI_STEP_DEG = 10
NUM_PHIS = 180 // PHI_STEP_DEG + 1         # 19 angles (0..180 deg)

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


def build_nec_deck(l1_mm: int, l2_mm: int, d_mm: int) -> str:
    """Build the exact 4nec2-runnable NEC-2 deck executed by the solver and stored in JSON."""
    half_l1 = (l1_mm / 2.0) * 1e-3
    half_l2 = (l2_mm / 2.0) * 1e-3
    d_m = d_mm * 1e-3
    lines = [
        "CM E26BYK 145 MHz 2-Element Parasitic Dipole (Driven + Passive) - Free Space",
        "CM Conductor: 3/8 inch (9.525 mm OD) Aluminum Tube (sigma = 3.77e7 S/m)",
        f"CM Driven L1 = {l1_mm} mm (X=0) | Passive L2 = {l2_mm} mm (X={d_mm} mm) | Spacing D = {d_mm} mm",
        "CE",
        f"GW 1 {NUM_SEGMENTS} 0 0 {-half_l1:.7f} 0 0 {half_l1:.7f} {TUBE_RADIUS_M:.7f}",
        f"GW 2 {NUM_SEGMENTS} {d_m:.7f} 0 {-half_l2:.7f} {d_m:.7f} 0 {half_l2:.7f} {TUBE_RADIUS_M:.7f}",
        "GE 0",
        "GN -1",
        f"LD 5 0 0 0 {ALUMINUM_CONDUCTIVITY}",
        "EK",
        f"EX 0 1 {FEED_SEGMENT} 0 1 0",
        f"FR 0 {NUM_FREQS} 0 0 {F_START_MHZ:.2f} {F_STEP_MHZ:.2f}",
        f"RP 0 1 {NUM_PHIS} 1000 90.0 0.0 0.0 {PHI_STEP_DEG:.1f}",
        "EN",
    ]
    return "\n".join(lines)


def parse_nec_output(text: str) -> list[dict]:
    """Parse per-frequency R, X, center currents (I1, I2), and H-plane gain pattern."""
    results: list[dict] = []
    lines = text.splitlines()
    n = len(lines)
    i = 0
    cur: dict | None = None

    while i < n:
        line = lines[i]
        if "FREQUENCY=" in line:
            m = FREQ_RE.search(line)
            if m:
                if cur is not None:
                    results.append(cur)
                cur = {
                    "freq": round(float(m.group(1)), 4),
                    "r": 0.0,
                    "x": 0.0,
                    "i1_mag": 0.0,
                    "i1_ph": 0.0,
                    "i2_mag": 0.0,
                    "i2_ph": 0.0,
                    "pat": [],
                }
        elif cur is not None and "ANTENNA INPUT PARAMETERS" in line:
            for j in range(i + 1, min(i + 8, n)):
                nums = FLOAT_SCI_RE.findall(lines[j])
                if len(nums) >= 6:
                    cur["r"] = float(nums[4])
                    cur["x"] = float(nums[5])
                    i = j
                    break
        elif cur is not None and "CURRENTS AND LOCATION" in line:
            # Scan lines until we capture center segments of tag 1 (seg 11) and tag 2 (seg 32)
            j = i + 1
            found1 = False
            found2 = False
            while j < n and not (found1 and found2):
                ln = lines[j]
                if "POWER BUDGET" in ln or "RADIATION PATTERNS" in ln:
                    break
                parts = ln.split()
                if len(parts) >= 10 and parts[0].isdigit() and parts[1].isdigit():
                    seg_no = int(parts[0])
                    tag_no = int(parts[1])
                    if tag_no == 1 and seg_no == FEED_SEGMENT:
                        cur["i1_mag"] = float(parts[8]) * 1000.0  # mA
                        cur["i1_ph"] = float(parts[9])            # deg
                        found1 = True
                    elif tag_no == 2 and seg_no == PASSIVE_CENTER_SEG:
                        cur["i2_mag"] = float(parts[8]) * 1000.0  # mA
                        cur["i2_ph"] = float(parts[9])            # deg
                        found2 = True
                j += 1
            i = j - 1
        elif cur is not None and "RADIATION PATTERNS" in line:
            j = i + 1
            pat: list[float] = []
            while j < n and len(pat) < NUM_PHIS:
                parts = lines[j].split()
                if len(parts) >= 5:
                    try:
                        theta = float(parts[0])
                        _phi = float(parts[1])
                        total_db = float(parts[4])
                        if abs(theta - 90.0) < 0.05:
                            pat.append(max(-40.0, total_db))
                    except ValueError:
                        pass
                j += 1
            cur["pat"] = pat
            i = j - 1
        i += 1

    if cur is not None:
        results.append(cur)
    return results


def extract_tracking_metrics(rows: list[dict]) -> dict[str, float | None]:
    """Compute sub-step interpolated resonant frequency (X=0) and min-VSWR frequency."""
    f_res: float | None = None
    r_res: float | None = None
    for k in range(len(rows) - 1):
        f1, r1, x1 = rows[k]["freq"], rows[k]["r"], rows[k]["x"]
        f2, r2, x2 = rows[k + 1]["freq"], rows[k + 1]["r"], rows[k + 1]["x"]
        if x1 <= 0.0 <= x2:
            t = -x1 / (x2 - x1) if abs(x2 - x1) > 1e-9 else 0.0
            r_cand = r1 + t * (r2 - r1)
            if r_cand < 350.0:
                f_res = round(f1 + t * (f2 - f1), 4)
                r_res = round(r_cand, 3)
                break

    swrs = [compute_swr(row["r"], row["x"]) for row in rows]
    best_i = min(range(len(swrs)), key=lambda idx: swrs[idx])
    f_min_swr = rows[best_i]["freq"]
    min_swr = swrs[best_i]
    if 0 < best_i < len(swrs) - 1:
        y1, y2, y3 = swrs[best_i - 1], swrs[best_i], swrs[best_i + 1]
        denom = y1 - 2.0 * y2 + y3
        if abs(denom) > 1e-9:
            d = 0.5 * (y1 - y3) / denom
            if abs(d) <= 1.0:
                f_min_swr = rows[best_i]["freq"] + d * F_STEP_MHZ
                min_swr = y2 - 0.25 * (y1 - y3) * d

    return {
        "f_res_mhz": f_res,
        "r_res_ohm": r_res,
        "f_min_swr_mhz": round(f_min_swr, 4),
        "min_swr": round(min_swr, 4),
    }


def simulate_one_point(
    i1: int, i2: int, id_: int, l1_mm: int, l2_mm: int, d_mm: int, work_root: Path
) -> tuple[int, int, int, str, list[dict], dict[str, float | None]]:
    """Run nec2dxs1K5.exe on one (l1_mm, l2_mm, d_mm) configuration."""
    work_dir = work_root / f"a{i1:02d}_b{i2:02d}_d{id_:02d}"
    work_dir.mkdir(parents=True, exist_ok=True)
    in_name = "in.nec"
    out_name = "out.txt"
    in_path = work_dir / in_name
    out_path = work_dir / out_name

    nec_code = build_nec_deck(l1_mm, l2_mm, d_mm)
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
            f"NEC output missing for L1={l1_mm} L2={l2_mm} D={d_mm}: {proc.stdout} {proc.stderr}"
        )

    out_text = out_path.read_text(encoding="ascii", errors="replace")
    parsed = parse_nec_output(out_text)
    if len(parsed) != NUM_FREQS:
        raise RuntimeError(
            f"Expected {NUM_FREQS} freqs for L1={l1_mm} L2={l2_mm} D={d_mm}, got {len(parsed)}"
        )
    for row in parsed:
        if len(row["pat"]) != NUM_PHIS:
            raise RuntimeError(
                f"Expected {NUM_PHIS} pattern angles at f={row['freq']} for L1={l1_mm} L2={l2_mm} D={d_mm}, got {len(row['pat'])}"
            )

    in_path.unlink(missing_ok=True)
    out_path.unlink(missing_ok=True)
    metrics = extract_tracking_metrics(parsed)
    return i1, i2, id_, nec_code, parsed, metrics


def write_formatted_json_lut(json_path: Path, js_path: Path, var_name: str, payload: dict) -> None:
    """Write readable line-per-entry 3D JSON LUT plus offline file:// JS wrapper."""
    lines = ["{"]
    lines.append(f'  "meta": {json.dumps(payload["meta"], indent=4).replace(chr(10), chr(10) + "  ")},')
    lines.append(f'  "l1_mm": {json.dumps(payload["l1_mm"])},')
    lines.append(f'  "l2_mm": {json.dumps(payload["l2_mm"])},')
    lines.append(f'  "d_mm": {json.dumps(payload["d_mm"])},')
    lines.append(f'  "freqs_mhz": {json.dumps(payload["freqs_mhz"])},')
    lines.append(f'  "phis_deg": {json.dumps(payload["phis_deg"])},')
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
        f"// Auto-generated 3D JSON LUT mirror for offline file:// loading (source: {json_path.name})\n"
        f"window.{var_name} = {compact_json};\n"
    )
    js_path.write_text(js_content, encoding="utf-8")


def main() -> None:
    if not NEC_EXE.exists():
        raise FileNotFoundError(f"4nec2 solver not found at {NEC_EXE}")

    repo_root = Path(__file__).resolve().parent.parent
    data_dir = repo_root / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    l1_list = list(range(L1_MIN_MM, L1_MAX_MM + 1, L1_STEP_MM))
    l2_list = list(range(L2_MIN_MM, L2_MAX_MM + 1, L2_STEP_MM))
    d_list = list(range(D_MIN_MM, D_MAX_MM + 1, D_STEP_MM))
    freqs_mhz = [round(F_START_MHZ + i * F_STEP_MHZ, 4) for i in range(NUM_FREQS)]
    phis_deg = [i * PHI_STEP_DEG for i in range(NUM_PHIS)]

    total_geoms = len(l1_list) * len(l2_list) * len(d_list)
    print(f"4nec2 Engine  : {NEC_EXE}")
    print(f"Tube Spec     : 3/8\" ({TUBE_OD_MM} mm OD) Aluminum (sigma={ALUMINUM_CONDUCTIVITY} S/m)")
    print(f"Driven L1     : {L1_MIN_MM}..{L1_MAX_MM} mm (step {L1_STEP_MM} mm -> {len(l1_list)} values)")
    print(f"Passive L2    : {L2_MIN_MM}..{L2_MAX_MM} mm (step {L2_STEP_MM} mm -> {len(l2_list)} values)")
    print(f"Spacing D     : {D_MIN_MM}..{D_MAX_MM} mm (step {D_STEP_MM} mm -> {len(d_list)} values)")
    print(f"Freq Sweep    : {F_START_MHZ}..{F_END_MHZ} MHz (step {F_STEP_MHZ} MHz -> {len(freqs_mhz)} freqs)")
    print(f"H-Plane Phis  : 0..180 deg (step {PHI_STEP_DEG} deg -> {len(phis_deg)} angles, symmetric 360 deg)")
    print(f"Total Grid    : {total_geoms:,} geometries x {len(freqs_mhz)} freqs = {total_geoms * len(freqs_mhz):,} NEC-2 points")

    t0 = time.perf_counter()
    results_grid: dict[tuple[int, int, int], tuple[str, list[dict], dict[str, float | None]]] = {}

    with tempfile.TemporaryDirectory(prefix="nec2_2elem_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        max_workers = min(16, (os.cpu_count() or 4))
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [
                pool.submit(simulate_one_point, i1, i2, id_, l1, l2, d, tmp_path)
                for i1, l1 in enumerate(l1_list)
                for i2, l2 in enumerate(l2_list)
                for id_, d in enumerate(d_list)
            ]
            done_count = 0
            for fut in as_completed(futures):
                i1, i2, id_, nec_code, rows, metrics = fut.result()
                results_grid[(i1, i2, id_)] = (nec_code, rows, metrics)
                done_count += 1
                if done_count % 500 == 0 or done_count == total_geoms:
                    elapsed = time.perf_counter() - t0
                    print(f"  Completed {done_count:4d}/{total_geoms} geometries ({elapsed:.1f}s)")

    entries = []
    missing_fres = 0
    for i1, l1 in enumerate(l1_list):
        for i2, l2 in enumerate(l2_list):
            for id_, d in enumerate(d_list):
                nec_code, rows, metrics = results_grid[(i1, i2, id_)]
                if metrics["f_res_mhz"] is None:
                    missing_fres += 1
                pat_flat = [int(round(g * 10)) for row in rows for g in row["pat"]]
                entries.append({
                    "l1_mm": l1,
                    "l2_mm": l2,
                    "d_mm": d,
                    "f_res_mhz": metrics["f_res_mhz"],
                    "r_res_ohm": metrics["r_res_ohm"],
                    "f_min_swr_mhz": metrics["f_min_swr_mhz"],
                    "min_swr": metrics["min_swr"],
                    "nec_code": nec_code,
                    "r_x100": [int(round(row["r"] * 100)) for row in rows],
                    "x_x100": [int(round(row["x"] * 100)) for row in rows],
                    "i1_ma_x100": [int(round(row["i1_mag"] * 100)) for row in rows],
                    "i1_ph_x10": [int(round(row["i1_ph"] * 10)) for row in rows],
                    "i2_ma_x100": [int(round(row["i2_mag"] * 100)) for row in rows],
                    "i2_ph_x10": [int(round(row["i2_ph"] * 10)) for row in rows],
                    "pat_x10": pat_flat,
                })

    payload = {
        "meta": {
            "schema": "nec2-json-lut-3d-2elem-v1",
            "title": "E26BYK 2-Element Parasitic Dipole (Driven L1 + Passive L2, Spacing D, Free Space)",
            "solver": "4nec2 nec2dxs1K5 (NEC-2 Double Precision, Method of Moments)",
            "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "tube_material": "Aluminum (sigma = 3.77e7 S/m)",
            "tube_od_inch": "3/8",
            "tube_od_mm": TUBE_OD_MM,
            "tube_radius_mm": TUBE_OD_MM / 2.0,
            "tube_radius_m": TUBE_RADIUS_M,
            "conductivity_s_m": ALUMINUM_CONDUCTIVITY,
            "environment": "Free Space (GN -1, Extended Thin-Wire Kernel EK)",
            "segments_per_element": NUM_SEGMENTS,
            "feed_segment": FEED_SEGMENT,
            "z0_ohm": Z0_OHM,
            "scale": 100,
            "current_scale": 100,
            "phase_scale": 10,
            "pattern_scale": 10,
        },
        "l1_mm": l1_list,
        "l2_mm": l2_list,
        "d_mm": d_list,
        "freqs_mhz": freqs_mhz,
        "phis_deg": phis_deg,
        "entries": entries,
    }

    json_path = data_dir / "two_elem_dipole145_freespace_lut.json"
    js_path = data_dir / "two_elem_dipole145_freespace_lut.js"
    write_formatted_json_lut(json_path, js_path, "TWO_ELEM_DIPOLE145_FREESPACE_LUT", payload)

    total_time = time.perf_counter() - t0
    print(f"\nDone in {total_time:.2f}s! (missing f_res = {missing_fres})")
    print(f"JSON Lookup Table : {json_path} ({json_path.stat().st_size / (1024 * 1024):.2f} MB)")
    print(f"JS Offline Mirror : {js_path} ({js_path.stat().st_size / (1024 * 1024):.2f} MB)")


if __name__ == "__main__":
    main()
