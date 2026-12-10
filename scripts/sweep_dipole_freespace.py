"""
Automated 4nec2 (NEC-2 double precision) parameter sweep for the
E26BYK 3/8" (9.525 mm OD) Aluminum Tube Half-Wave Dipole in Free Space.

Sweeps:
  - Total tube length L : 500 mm to 1500 mm (step 1 mm -> 1,001 lengths)
  - Frequency f         : 134.0 MHz to 157.0 MHz (step 0.25 MHz -> 93 frequencies)
  - Total NEC-2 points  : 93,093 points

Outputs:
  - data/dipole145_freespace_lut.csv : Full human-readable lookup table
  - data/dipole145_freespace_lut.js  : Compact JS lookup table for web visualization
"""

from __future__ import annotations

import csv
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
NUM_SEGMENTS = 21                          # Odd segment count; center feed = 11
FEED_SEGMENT = (NUM_SEGMENTS + 1) // 2
Z0_OHM = 50.0

# Sweep ranges
L_MIN_MM = 500
L_MAX_MM = 1500
L_STEP_MM = 1

F_START_MHZ = 134.0
F_END_MHZ = 157.0
F_STEP_MHZ = 0.25
NUM_FREQS = int(round((F_END_MHZ - F_START_MHZ) / F_STEP_MHZ)) + 1  # 93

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


def build_nec_input(length_mm: int) -> str:
    half_len_m = (length_mm / 2.0) * 1e-3
    return (
        f"CM E26BYK 3/8-inch Aluminum Tube Dipole Free Space L={length_mm}mm\n"
        f"CE\n"
        f"GW 1 {NUM_SEGMENTS} 0 0 {-half_len_m:.7f} 0 0 {half_len_m:.7f} {TUBE_RADIUS_M:.7f}\n"
        f"GE 0\n"
        f"GN -1\n"
        f"LD 5 0 0 0 {ALUMINUM_CONDUCTIVITY}\n"
        f"EK\n"
        f"EX 0 1 {FEED_SEGMENT} 0 1 0\n"
        f"PQ -1\n"
        f"PT -1\n"
        f"FR 0 {NUM_FREQS} 0 0 {F_START_MHZ:.4f} {F_STEP_MHZ:.4f}\n"
        f"XQ\n"
        f"EN\n"
    )


def parse_nec_output(text: str) -> list[tuple[float, float, float]]:
    """
    Parse (freq_mhz, R_ohm, X_ohm) from NEC-2 output.
    Uses scientific-notation regex so adjacent negative numbers like
    '5.43537E+01-6.33514E+01' are parsed accurately.
    """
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
            # Data row follows header lines (usually i+3 or i+4)
            for j in range(i + 1, min(i + 8, n)):
                nums = FLOAT_SCI_RE.findall(lines[j])
                if len(nums) >= 6:
                    # Columns: V_real, V_imag, I_real, I_imag, Z_real, Z_imag, Y_real, Y_imag, Power
                    r_ohm = float(nums[4])
                    x_ohm = float(nums[5])
                    results.append((round(current_freq, 4), r_ohm, x_ohm))
                    i = j
                    break
        i += 1
    return results


def simulate_one_length(length_mm: int, work_root: Path) -> tuple[int, list[tuple[float, float, float]]]:
    """Run nec2dxs1K5.exe for a single tube length in an isolated subdir using short filenames."""
    work_dir = work_root / f"r{length_mm}"
    work_dir.mkdir(parents=True, exist_ok=True)
    in_name = "in.inp"
    out_name = "out.txt"
    in_path = work_dir / in_name
    out_path = work_dir / out_name

    in_path.write_text(build_nec_input(length_mm), encoding="ascii")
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
        raise RuntimeError(f"NEC output missing for L={length_mm}mm: {proc.stdout} {proc.stderr}")

    out_text = out_path.read_text(encoding="ascii", errors="replace")
    parsed = parse_nec_output(out_text)
    if len(parsed) != NUM_FREQS:
        raise RuntimeError(
            f"Expected {NUM_FREQS} frequency points for L={length_mm}mm, got {len(parsed)}"
        )

    # Clean temporary files immediately
    in_path.unlink(missing_ok=True)
    out_path.unlink(missing_ok=True)
    return length_mm, parsed


def main() -> None:
    if not NEC_EXE.exists():
        raise FileNotFoundError(f"4nec2 solver not found at {NEC_EXE}")

    repo_root = Path(__file__).resolve().parent.parent
    data_dir = repo_root / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    lengths_mm = list(range(L_MIN_MM, L_MAX_MM + 1, L_STEP_MM))
    freqs_mhz = [round(F_START_MHZ + i * F_STEP_MHZ, 4) for i in range(NUM_FREQS)]

    print(f"4nec2 Engine : {NEC_EXE}")
    print(f"Tube Spec    : 3/8\" ({TUBE_OD_MM} mm OD) Aluminum (sigma={ALUMINUM_CONDUCTIVITY} S/m)")
    print(f"Length Sweep : {L_MIN_MM}..{L_MAX_MM} mm (step {L_STEP_MM} mm -> {len(lengths_mm)} lengths)")
    print(f"Freq Sweep   : {F_START_MHZ}..{F_END_MHZ} MHz (step {F_STEP_MHZ} MHz -> {len(freqs_mhz)} freqs)")
    print(f"Total Grid   : {len(lengths_mm) * len(freqs_mhz):,} simulation points")

    t0 = time.perf_counter()
    results_by_length: dict[int, list[tuple[float, float, float]]] = {}

    # Use C:\Temp or system temp with short directory path so cwd stays clean and fast
    with tempfile.TemporaryDirectory(prefix="nec2_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        max_workers = min(16, (os.cpu_count() or 4))
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {
                pool.submit(simulate_one_length, L, tmp_path): L
                for L in lengths_mm
            }
            done_count = 0
            for fut in as_completed(futures):
                L, rows = fut.result()
                results_by_length[L] = rows
                done_count += 1
                if done_count % 200 == 0 or done_count == len(lengths_mm):
                    elapsed = time.perf_counter() - t0
                    print(f"  Completed {done_count:4d}/{len(lengths_mm)} lengths ({elapsed:.1f}s)")

    # Write CSV lookup table
    csv_path = data_dir / "dipole145_freespace_lut.csv"
    r_flat_x100: list[int] = []
    x_flat_x100: list[int] = []

    with csv_path.open("w", newline="", encoding="utf-8") as f_csv:
        writer = csv.writer(f_csv)
        writer.writerow([
            "length_mm",
            "arm_length_mm",
            "freq_mhz",
            "R_ohm",
            "X_ohm",
            "Z_mag_ohm",
            "SWR_50",
        ])
        for L in lengths_mm:
            arm_mm = round(L / 2.0, 2)
            rows = results_by_length[L]
            for freq, r_ohm, x_ohm in rows:
                z_mag = math.hypot(r_ohm, x_ohm)
                swr = compute_swr(r_ohm, x_ohm, Z0_OHM)
                writer.writerow([
                    L,
                    f"{arm_mm:.1f}",
                    f"{freq:.2f}",
                    f"{r_ohm:.3f}",
                    f"{x_ohm:.3f}",
                    f"{z_mag:.3f}",
                    f"{swr:.3f}",
                ])
                r_flat_x100.append(int(round(r_ohm * 100)))
                x_flat_x100.append(int(round(x_ohm * 100)))

    # Write compact JS lookup table for direct offline/online browser loading
    js_path = data_dir / "dipole145_freespace_lut.js"
    payload = {
        "meta": {
            "title": "E26BYK Half-Wave Dipole (Free Space)",
            "solver": "4nec2 nec2dxs1K5 (NEC-2 Double Precision, Method of Moments)",
            "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "tube_material": "Aluminum (sigma = 3.77e7 S/m)",
            "tube_od_inch": "3/8",
            "tube_od_mm": TUBE_OD_MM,
            "tube_radius_mm": TUBE_OD_MM / 2.0,
            "environment": "Free Space (GN -1, Extended Thin-Wire Kernel EK)",
            "segments": NUM_SEGMENTS,
            "feed_segment": FEED_SEGMENT,
            "z0_ohm": Z0_OHM,
            "scale": 100,
        },
        "lengths_mm": lengths_mm,
        "freqs_mhz": freqs_mhz,
        "r_x100": r_flat_x100,
        "x_x100": x_flat_x100,
    }
    js_content = (
        "// Auto-generated by scripts/sweep_dipole_freespace.py using real 4nec2 (nec2dxs1K5.exe) output\n"
        "window.DIPOLE145_FREESPACE_LUT = "
        + json.dumps(payload, separators=(",", ":"))
        + ";\n"
    )
    js_path.write_text(js_content, encoding="utf-8")

    total_time = time.perf_counter() - t0
    print(f"\nDone in {total_time:.2f}s!")
    print(f"CSV Lookup Table : {csv_path} ({csv_path.stat().st_size / 1024:.1f} KB)")
    print(f"JS Data Bundle   : {js_path} ({js_path.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
