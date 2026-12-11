# E26BYK Dipole-145 & Moxon-145 Antenna Project

> Design, parametric analysis, and interactive visualization tools for 145 MHz (2m VHF) Dipole and Moxon amateur radio antennas built from **3/8" (9.525 mm OD) aluminum tubing**.

---

## Introduction

Building your own antenna is an essential journey for every amateur radio operator. Because RF engineering requires a very different perspective from conventional electronics, this project provides simulation-backed tools to explore how antenna geometry and design parameters affect RF performance—validated through physical builds and real-world testing.

## Design Philosophy: From Recipe to Understanding

Relying solely on a pre-made "recipe"—or even optimizing a single point design in simulation and building directly to those dimensions—is rarely enough. In practice, manufacturing tolerances, materials, feedlines, and the surrounding environment inevitably detune a physical antenna.

Instead of chasing a single theoretical optimum, the goal of this project is to **move antenna design from following recipes to understanding parameter sensitivity**. By mapping how each physical feature influences resonance, impedance, SWR, and radiation pattern, you gain a clear, practical strategy for tuning and modifying your antenna in the real world.

## Hardware Baseline

- **Conductor Material:** Aluminum tube ($\sigma \approx 3.77 \times 10^7\text{ S/m}$)
- **Tube Outer Diameter (OD):** **3/8 inch (9.525 mm)**, radius $a = 4.7625\text{ mm}$
- **Reference Impedance ($Z_0$):** $50\ \Omega$
- **Target Band:** 2m Amateur Radio Band ($144\text{--}146\text{ MHz}$, centered at $145\text{ MHz}$)

## Workflow & Methodology

1. **Electromagnetic Simulation ([4nec2](https://www.qsl.net/4nec2/))**  
   Simulate RF behavior across multi-dimensional parameter sweeps using **4nec2** (`nec2dxs1K5` NEC-2 double-precision solver), modeling wire/tube antennas via the **Method of Moments (MoM)**.
2. **Lookup Tables & Interactive Web Visualization**  
   Store real 4nec2 simulation sweeps in JSON lookup tables, where every entry holds the **exact NEC deck that was simulated** (`nec_code`) next to its $R(f)$ / $X(f)$ results. Explore them through an interactive web dashboard (`index.html`) with sliders to vary geometry and frequency while observing **Impedance ($R, X, |Z|$)** and **VSWR ($50\ \Omega$)** in real time.
3. **Physical Build & Field Tuning**  
   Construct the **145 MHz Dipole** and **145 MHz Moxon** antennas from 3/8" aluminum tubing, compare measured results against simulation trends, and apply parameter-driven tuning strategies.

## Simulation Modules

### 1. Vertical Half-Wave Dipole (Free Space)
- **Tube Diameter:** 3/8" ($9.525\text{ mm}$ OD) aluminum tube
- **Environment:** Free space (`GN -1`), Extended Thin-Wire Kernel (`EK`), Vertical Polarization ($Z$-axis)
- **Total Tube Length Sweep ($L$):** $500\text{ mm}$ to $1500\text{ mm}$ ($1\text{ mm}$ step)
- **Frequency Sweep ($f$):** $134\text{ MHz}$ to $157\text{ MHz}$ ($0.25\text{ MHz}$ step)
- **Outputs Visualized:** Live-scaled Vertical Dipole geometry, Input Impedance ($R, X, |Z|$) with Zero-Reactance ($X = 0$) resonance point tracking, $50\ \Omega$ VSWR with Lowest-SWR point tracking, and interactive Normalized $50\ \Omega$ Smith Chart with auto-layout show/hide panel controls

### 2. Bent-Tip Dipole / Moxon Driven Element (2D `L × Bend%` Sweep, Free Space)
- **Total Wire Length Sweep ($L = A + 2B$):** $880\text{ mm}$ to $1120\text{ mm}$ ($4\text{ mm}$ step $\rightarrow 61$ lengths; $3/8\text{"}$ / $9.525\text{ mm}$ OD aluminum tube)
- **Tip Bending Sweep ($2B / L$):** $0.0\%$ to $90.0\%$ of total length ($1.0\%$ step $\rightarrow 91$ ratios; each $90^\circ$ bent tail $B = 0\%$ to $45\%$ of $L$, straight driven span $A = L - 2B$)
- **Frequency Sweep ($f$):** $122.0\text{ MHz}$ to $172.0\text{ MHz}$ ($0.5\text{ MHz}$ step $\rightarrow 101$ frequencies; $560,651$ 4nec2 points)
- **Outputs Visualized:** Length & bend-ratio sliders, NEC-parsed C-shape blueprint with $0\%$ unbent ghost reference, Input Impedance ($R, X, |Z|$), $50\ \Omega$ VSWR, Normalized $50\ \Omega$ Smith Chart, **2D $L \times \text{Bent Ratio}$ Map** tracking both **iso-resonant frequency ($f_{\text{res}}$)** and **iso-minimum-VSWR frequency ($f_{\text{min SWR}}$)** contour lines, and live **4nec2 `.nec` code box** (`Stored LUT`, `SY` parametric, or numeric `GW` cards) with copy and `.nec` download

### 3. 2-Element Parasitic Dipole (Driven + Passive Element, Free Space)
- **Driven Element Length ($L_1$, $X=0$):** $860\text{ mm}$ to $1060\text{ mm}$ ($20\text{ mm}$ step $\rightarrow 11$ lengths)
- **Passive Element Length ($L_2$, $X=+D$):** $820\text{ mm}$ to $1100\text{ mm}$ ($20\text{ mm}$ step $\rightarrow 15$ lengths; covers Director $L_2 < L_1$ and Reflector $L_2 > L_1$)
- **Element Spacing ($D$):** $100\text{ mm}$ to $600\text{ mm}$ ($25\text{ mm}$ step $\rightarrow 21$ spacings)
- **Frequency Sweep ($f$):** $130.0\text{ MHz}$ to $164.0\text{ MHz}$ ($1.0\text{ MHz}$ step $\rightarrow 35$ frequencies; $3,465$ geometries / $121,275$ 4nec2 points)
- **Outputs Visualized:** Live 2-element geometry with beam direction, Input Impedance & Resistance ($R, X, |Z|$) with resonant frequency ($f_{\text{res}}$), $50\ \Omega$ VSWR, **Element Current Magnitudes ($|I_1|, |I_2|$) & Phase Shift ($\Delta\phi = \angle I_2 - \angle I_1$)** with phasor inset, **H-Plane Polar Radiation Pattern** ($\theta = 90^\circ$, full $360^\circ$ with Max Gain, F/B ratio, and $-3\text{ dB}$ beamwidth), and `.nec` export

## Project Structure

```text
.
├── index.html                               # Multi-tab interactive visualizer (Straight Dipole + Bent-Tip Dipole)
├── models/
│   ├── dipole145_freespace.nec              # Parametric 4nec2 model: Straight Half-Wave Dipole
│   ├── bent_dipole145_freespace.nec         # Parametric 4nec2 model: Bent-Tip Dipole (Moxon Driven)
│   └── two_elem_dipole145_freespace.nec     # Parametric 4nec2 model: 2-Element Parasitic Dipole
├── scripts/
│   ├── sweep_dipole_freespace.py            # Batch 4nec2 sweep runner: Straight Dipole
│   ├── sweep_bent_dipole_freespace.py       # Batch 4nec2 sweep runner: Constant-L Bent-Tip Dipole
│   └── sweep_two_elem_dipole_freespace.py   # Batch 4nec2 sweep runner: 2-Element Parasitic Dipole
├── data/
│   ├── dipole145_freespace_lut.json         # Straight Dipole JSON LUT (NEC deck + R/X per length)
│   ├── dipole145_freespace_lut.js           # Same data as a JS global, so index.html works from file://
│   ├── bent_dipole145_freespace_lut.json    # Bent-Tip Dipole JSON LUT (NEC deck + R/X per bend %)
│   ├── bent_dipole145_freespace_lut.js      # Same data as a JS global, so index.html works from file://
│   ├── two_elem_dipole145_freespace_lut.json # 2-Element Dipole 3D JSON LUT (R/X, currents, pattern)
│   └── two_elem_dipole145_freespace_lut.js  # Same data as a JS global, so index.html works from file://
└── README.md
```

## JSON Lookup Table Format (`nec2-json-lut-v2`)

```json
{
  "meta": { "schema": "nec2-json-lut-v2", "solver": "4nec2 nec2dxs1K5 ...", "scale": 100, "z0_ohm": 50.0 },
  "freqs_mhz": [134.0, 134.25, "...", 157.0],
  "entries": [
    { "bend_pct": 22.0, "a_mm": 749.58, "b_mm": 105.71, "nec_code": "CM ...\nGW 1 33 ...\nEX 0 1 17 0 1 0\nFR 0 93 0 0 134.00 0.25\nXQ\nEN",
      "r_x100": ["..."], "x_x100": ["..."] }
  ]
}
```

- `nec_code` is the exact deck sent to `nec2dxs1K5.exe`. You can paste it into 4nec2 and run it to reproduce the stored results.
- `r_x100` / `x_x100` hold R and X in Ω × 100, one value per entry in `freqs_mhz`.
- In the web page, the **antenna geometry view is drawn by parsing this NEC code** (`GW`, `SY`, `GS`, `EX` cards). It shows each wire, every segment boundary, wire junctions, and the feed segment. The footer checks the summed wire length, the feed segment, and the wire connections against the expected values, so a wrong deck shows up straight away.

## References

- [4nec2 — NEC-based Antenna Modeler and Optimizer (Arie Voors)](https://www.qsl.net/4nec2/)
- Numerical Electromagnetics Code (NEC-2) — *Method of Moments (MoM)* electromagnetic modeling

---

**Author:** E26BYK
