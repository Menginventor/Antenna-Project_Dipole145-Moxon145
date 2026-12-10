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
   Store real 4nec2 simulation sweeps in structured lookup tables (`CSV` / `JS`) and explore them through an interactive web dashboard (`index.html`) with sliders to vary geometry and frequency while observing **Impedance ($R, X, |Z|$)** and **VSWR ($50\ \Omega$)** in real time.
3. **Physical Build & Field Tuning**  
   Construct the **145 MHz Dipole** and **145 MHz Moxon** antennas from 3/8" aluminum tubing, compare measured results against simulation trends, and apply parameter-driven tuning strategies.

## Simulation Modules

### 1. Half-Wave Dipole (Free Space)
- **Tube Diameter:** 3/8" ($9.525\text{ mm}$ OD) aluminum tube
- **Environment:** Free space (`GN -1`), Extended Thin-Wire Kernel (`EK`)
- **Total Tube Length Sweep ($L$):** $500\text{ mm}$ to $1500\text{ mm}$
- **Frequency Sweep ($f$):** $134\text{ MHz}$ to $157\text{ MHz}$
- **Outputs Visualized:** Input Resistance ($R$), Reactance ($X$), Impedance Magnitude ($|Z|$), and $50\ \Omega$ SWR across both frequency and tube length

## Project Structure

```text
.
├── index.html                          # Interactive parameter visualizer (Impedance & SWR)
├── models/
│   └── dipole145_freespace.nec         # Parametric 4nec2 model (3/8" Al tube, free space)
├── scripts/
│   └── sweep_dipole_freespace.py       # Batch sweep runner using local 4nec2 NEC-2 engine
├── data/
│   ├── dipole145_freespace_lut.csv     # Full 4nec2 simulation lookup table (CSV)
│   └── dipole145_freespace_lut.js      # Lookup table data bundle for offline/online web UI
└── README.md
```

## References

- [4nec2 — NEC-based Antenna Modeler and Optimizer (Arie Voors)](https://www.qsl.net/4nec2/)
- Numerical Electromagnetics Code (NEC-2) — *Method of Moments (MoM)* electromagnetic modeling

---

**Author:** E26BYK
