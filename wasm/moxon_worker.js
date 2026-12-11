import init, { run } from "./nec2.js";

const TUBE_OD_MM = 9.525;
const TUBE_RAD_M = (TUBE_OD_MM / 2) * 1e-3; // 0.0047625 m
const AL_COND = 37700000;                   // S/m
const F_START = 132.0;
const F_STEP = 1.0;
const NUM_FREQS = 31;                       // 132..162 MHz
const PHI_STEP = 7.5;
const NUM_PHIS = 25;                        // 0..180 deg (symmetric 360)
const MIN_A_MM = 40.0;                      // Minimum straight span so tips don't collide

let readyPromise = null;

function ensureInit() {
  if (!readyPromise) {
    readyPromise = init(new URL("./nec2_bg.wasm", import.meta.url));
  }
  return readyPromise;
}

function solveMoxonGeometry(l1Mm, l2Mm, dMm, gMm) {
  // Exact Moxon rectangle fold solution:
  //   A + 2*B1 = L1,  A + 2*B2 = L2,  B1 + B2 + G = D
  const aMm = (l1Mm + l2Mm) / 2 - (dMm - gMm);
  const b1Mm = (l1Mm - aMm) / 2;
  const b2Mm = (l2Mm - aMm) / 2;

  const minD = Math.abs(l1Mm - l2Mm) / 2 + gMm;
  const maxD = (l1Mm + l2Mm) / 2 - MIN_A_MM + gMm;

  let valid = true;
  let reason = null;
  if (b1Mm < -1e-6 || b2Mm < -1e-6) {
    valid = false;
    reason = `Spacing D (${dMm} mm) is too small for |L₁ − L₂| = ${Math.abs(l1Mm - l2Mm)} mm and G = ${gMm} mm. Need D ≥ ${Math.ceil(minD)} mm.`;
  } else if (aMm < MIN_A_MM - 1e-6) {
    valid = false;
    reason = `Spacing D (${dMm} mm) is too large: center span A would shrink to ${aMm.toFixed(1)} mm (< ${MIN_A_MM} mm). Need D ≤ ${Math.floor(maxD)} mm.`;
  }

  return {
    valid,
    reason,
    minD: Math.ceil(minD),
    maxD: Math.floor(maxD),
    aMm: Math.max(0, aMm),
    b1Mm: Math.max(0, b1Mm),
    b2Mm: Math.max(0, b2Mm),
  };
}

function buildMoxonDeck(l1Mm, l2Mm, dMm, gMm, passiveOn, geom) {
  const targetSegMm = Math.max(24.0, Math.max(l1Mm, l2Mm) / 35.0);
  let nA = Math.max(3, Math.round(geom.aMm / targetSegMm));
  if (nA % 2 === 0) nA += 1;
  const feedSeg = (nA + 1) / 2;

  const nB1 = geom.b1Mm > 0.5 ? Math.max(1, Math.round(geom.b1Mm / targetSegMm)) : 0;
  const nB2 = passiveOn && geom.b2Mm > 0.5 ? Math.max(1, Math.round(geom.b2Mm / targetSegMm)) : 0;

  const halfA = (geom.aMm / 2) * 1e-3;
  const b1M = geom.b1Mm * 1e-3;
  const b2M = geom.b2Mm * 1e-3;
  const dM = dMm * 1e-3;

  const lines = [
    passiveOn
      ? "CM E26BYK 145 MHz Moxon Rectangle (Driven + Passive) - Free Space"
      : "CM E26BYK 145 MHz Moxon Driven Element Only (Passive Removed) - Free Space",
    "CM Conductor: 3/8 inch (9.525 mm OD) Aluminum Tube (sigma = 3.77e7 S/m)",
    `CM L1=${l1Mm}mm L2=${l2Mm}mm D=${dMm}mm G=${gMm}mm | A=${geom.aMm.toFixed(1)}mm B1=${geom.b1Mm.toFixed(1)}mm B2=${geom.b2Mm.toFixed(1)}mm`,
    "CE",
    `GW 1 ${nA} 0 0 ${(-halfA).toFixed(7)} 0 0 ${halfA.toFixed(7)} ${TUBE_RAD_M.toFixed(7)}`,
  ];

  if (nB1 > 0) {
    lines.push(`GW 2 ${nB1} 0 0 ${halfA.toFixed(7)} ${b1M.toFixed(7)} 0 ${halfA.toFixed(7)} ${TUBE_RAD_M.toFixed(7)}`);
    lines.push(`GW 3 ${nB1} 0 0 ${(-halfA).toFixed(7)} ${b1M.toFixed(7)} 0 ${(-halfA).toFixed(7)} ${TUBE_RAD_M.toFixed(7)}`);
  }

  // 0-based segment indices for center current extraction
  const drivenCenterIdx = feedSeg - 1;
  let passiveCenterIdx = -1;

  if (passiveOn) {
    passiveCenterIdx = nA + 2 * nB1 + (feedSeg - 1);
    lines.push(`GW 4 ${nA} ${dM.toFixed(7)} 0 ${(-halfA).toFixed(7)} ${dM.toFixed(7)} 0 ${halfA.toFixed(7)} ${TUBE_RAD_M.toFixed(7)}`);
    if (nB2 > 0) {
      const tipX = dM - b2M;
      lines.push(`GW 5 ${nB2} ${dM.toFixed(7)} 0 ${halfA.toFixed(7)} ${tipX.toFixed(7)} 0 ${halfA.toFixed(7)} ${TUBE_RAD_M.toFixed(7)}`);
      lines.push(`GW 6 ${nB2} ${dM.toFixed(7)} 0 ${(-halfA).toFixed(7)} ${tipX.toFixed(7)} 0 ${(-halfA).toFixed(7)} ${TUBE_RAD_M.toFixed(7)}`);
    }
  }

  lines.push(
    "GE 0",
    "GN -1",
    `LD 5 0 0 0 ${AL_COND}`,
    "EK",
    `EX 0 1 ${feedSeg} 0 1 0`,
    `FR 0 ${NUM_FREQS} 0 0 ${F_START.toFixed(2)} ${F_STEP.toFixed(2)}`,
    `RP 0 1 ${NUM_PHIS} 1000 90.0 0.0 0.0 ${PHI_STEP.toFixed(1)}`,
    "EN"
  );

  return { deck: lines.join("\n"), drivenCenterIdx, passiveCenterIdx, nA, nB1, nB2 };
}

self.onmessage = async (ev) => {
  const { reqId, l1Mm, l2Mm, dMm, gMm, passiveOn } = ev.data;
  try {
    const geom = solveMoxonGeometry(l1Mm, l2Mm, dMm, gMm);
    if (!geom.valid) {
      self.postMessage({ reqId, valid: false, geom });
      return;
    }

    await ensureInit();
    const { deck, drivenCenterIdx, passiveCenterIdx, nA, nB1, nB2 } = buildMoxonDeck(
      l1Mm, l2Mm, dMm, gMm, passiveOn, geom
    );

    const t0 = performance.now();
    const out = run(deck);
    const elapsedMs = performance.now() - t0;

    if (out.error || !out.jobs || !out.jobs.length) {
      self.postMessage({
        reqId,
        valid: false,
        geom: { ...geom, valid: false, reason: `NEC-2 error: ${out.error || "no solution"}` },
      });
      return;
    }

    const sols = out.jobs[0].solutions;
    const nF = sols.length;
    const freqs = new Float32Array(nF);
    const R = new Float32Array(nF);
    const X = new Float32Array(nF);
    const I1M = new Float32Array(nF);
    const I1P = new Float32Array(nF);
    const I2M = new Float32Array(nF);
    const I2P = new Float32Array(nF);
    const PAT = new Float32Array(nF * NUM_PHIS);

    for (let fi = 0; fi < nF; fi++) {
      const s = sols[fi];
      freqs[fi] = s.frequency;
      const [r, x] = s.sources[0].impedance;
      R[fi] = r;
      X[fi] = x;

      const c1 = s.currents[drivenCenterIdx] || [0, 0];
      I1M[fi] = Math.hypot(c1[0], c1[1]) * 1000.0;
      I1P[fi] = (Math.atan2(c1[1], c1[0]) * 180.0) / Math.PI;

      if (passiveOn && passiveCenterIdx >= 0 && s.currents[passiveCenterIdx]) {
        const c2 = s.currents[passiveCenterIdx];
        I2M[fi] = Math.hypot(c2[0], c2[1]) * 1000.0;
        I2P[fi] = (Math.atan2(c2[1], c2[0]) * 180.0) / Math.PI;
      }

      const pat = s.patterns[0] ? s.patterns[0].gainTotal : [];
      const baseP = fi * NUM_PHIS;
      for (let pi = 0; pi < NUM_PHIS; pi++) {
        const g = pi < pat.length ? pat[pi] : -40.0;
        PAT[baseP + pi] = Math.max(-40.0, g);
      }
    }

    self.postMessage(
      {
        reqId,
        valid: true,
        geom,
        deck,
        elapsedMs,
        segInfo: { nA, nB1, nB2 },
        freqs,
        R,
        X,
        I1M,
        I1P,
        I2M,
        I2P,
        PAT,
      },
      [freqs.buffer, R.buffer, X.buffer, I1M.buffer, I1P.buffer, I2M.buffer, I2P.buffer, PAT.buffer]
    );
  } catch (err) {
    self.postMessage({
      reqId,
      valid: false,
      geom: { valid: false, reason: String(err && err.message ? err.message : err) },
    });
  }
};
