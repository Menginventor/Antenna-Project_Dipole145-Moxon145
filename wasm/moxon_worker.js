import init, { run } from "./nec2.js";

const TUBE_OD_MM = 9.525;
const TUBE_RAD_M = (TUBE_OD_MM / 2) * 1e-3; // 0.0047625 m
const AL_COND = 37700000;                   // S/m
const F_START = 132.0;
const F_STEP = 1.0;
const NUM_FREQS = 31;                       // 132..162 MHz
const PHI_STEP = 7.5;
const NUM_PHIS = 25;                        // 0..180 deg (symmetric 360)
const MIN_A_MM = 40.0;
const Z0_OHM = 50.0;

let readyPromise = null;

function ensureInit() {
  if (!readyPromise) {
    readyPromise = init(new URL("./nec2_bg.wasm", import.meta.url));
  }
  return readyPromise;
}

function computeSwr(r, x) {
  if (r <= 0) return 999.0;
  const num = Math.hypot(r - Z0_OHM, x);
  const den = Math.hypot(r + Z0_OHM, x);
  const g = den > 0 ? num / den : 1.0;
  return g >= 0.998 ? 999.0 : (1.0 + g) / (1.0 - g);
}

function solveMoxonGeometry(l1Mm, l2Mm, dMm, gMm) {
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

function buildMoxonDeck(l1Mm, l2Mm, dMm, gMm, passiveOn, geom, singleFreqMhz = null) {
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

  const frLine = singleFreqMhz !== null
    ? `FR 0 1 0 0 ${singleFreqMhz.toFixed(4)} 0`
    : `FR 0 ${NUM_FREQS} 0 0 ${F_START.toFixed(2)} ${F_STEP.toFixed(2)}`;
  const rpLine = singleFreqMhz !== null
    ? `RP 0 1 2 1000 90.0 0.0 0.0 180.0`
    : `RP 0 1 ${NUM_PHIS} 1000 90.0 0.0 0.0 ${PHI_STEP.toFixed(1)}`;

  lines.push(
    "GE 0",
    "GN -1",
    `LD 5 0 0 0 ${AL_COND}`,
    "EK",
    `EX 0 1 ${feedSeg} 0 1 0`,
    frLine,
    rpLine,
    "EN"
  );

  return { deck: lines.join("\n"), drivenCenterIdx, passiveCenterIdx, nA, nB1, nB2 };
}

function buildTwoElemDeck(l1Mm, l2Mm, dMm, singleFreqMhz = null) {
  const nSeg = 21;
  const feedSeg = 11;
  const halfL1 = (l1Mm / 2) * 1e-3;
  const halfL2 = (l2Mm / 2) * 1e-3;
  const dM = dMm * 1e-3;
  const frLine = singleFreqMhz !== null
    ? `FR 0 1 0 0 ${singleFreqMhz.toFixed(4)} 0`
    : `FR 0 ${NUM_FREQS} 0 0 ${F_START.toFixed(2)} ${F_STEP.toFixed(2)}`;
  const rpLine = singleFreqMhz !== null
    ? `RP 0 1 2 1000 90.0 0.0 0.0 180.0`
    : `RP 0 1 ${NUM_PHIS} 1000 90.0 0.0 0.0 ${PHI_STEP.toFixed(1)}`;
  const lines = [
    "CM E26BYK 145 MHz 2-Element Parasitic Dipole (Driven + Passive) - Free Space",
    "CM Conductor: 3/8 inch (9.525 mm OD) Aluminum Tube (sigma = 3.77e7 S/m)",
    `CM Driven L1 = ${l1Mm} mm (X=0) | Passive L2 = ${l2Mm} mm (X=${dMm} mm) | Spacing D = ${dMm} mm`,
    "CE",
    `GW 1 ${nSeg} 0 0 ${(-halfL1).toFixed(7)} 0 0 ${halfL1.toFixed(7)} ${TUBE_RAD_M.toFixed(7)}`,
    `GW 2 ${nSeg} ${dM.toFixed(7)} 0 ${(-halfL2).toFixed(7)} ${dM.toFixed(7)} 0 ${halfL2.toFixed(7)} ${TUBE_RAD_M.toFixed(7)}`,
    "GE 0",
    "GN -1",
    `LD 5 0 0 0 ${AL_COND}`,
    "EK",
    `EX 0 1 ${feedSeg} 0 1 0`,
    frLine,
    rpLine,
    "EN",
  ];
  return { deck: lines.join("\n"), drivenCenterIdx: feedSeg - 1, passiveCenterIdx: nSeg + (feedSeg - 1) };
}

function scoreObjective(fbDb, maxGain, swr, swrMax, objective) {
  const excess = Math.max(0, swr - swrMax);
  if (objective === "gain") {
    const penalty = excess > 0 ? (18.0 * excess + 60.0 * excess * excess + 3.0) : 0.0;
    return maxGain - penalty;
  }
  const penalty = excess > 0 ? (45.0 * excess + 120.0 * excess * excess + 8.0) : 0.0;
  const gainPen = maxGain < 2.5 ? (2.5 - maxGain) * 15.0 : 0.0;
  return fbDb - penalty - gainPen;
}

function evaluateTwoElemCandidate(l1Mm, l2Mm, dMm, freqMhz, swrMax, objective = "fb") {
  const { deck } = buildTwoElemDeck(l1Mm, l2Mm, dMm, freqMhz);
  const out = run(deck);
  if (out.error || !out.jobs || !out.jobs.length || !out.jobs[0].solutions.length) {
    return { valid: false, fitness: -1e6, fbDb: 0, swr: 999, r: 0, x: 0, maxGain: -40 };
  }
  const sol = out.jobs[0].solutions[0];
  const [r, x] = sol.sources[0].impedance;
  const swr = computeSwr(r, x);
  const pat = sol.patterns[0] ? sol.patterns[0].gainTotal : [-40, -40];
  const g0 = Math.max(-40, pat[0] ?? -40);
  const g180 = Math.max(-40, pat[1] ?? -40);
  const fbDb = Math.abs(g0 - g180);
  const maxGain = Math.max(g0, g180);
  const fitness = scoreObjective(fbDb, maxGain, swr, swrMax, objective);
  return { valid: true, fitness, fbDb, swr, r, x, maxGain, g0, g180 };
}

// Fast single-frequency evaluation for CMA-ES (~2 ms per candidate!)
function evaluateCandidate(l1Mm, l2Mm, dMm, gMm, freqMhz, swrMax, objective = "fb") {
  const geom = solveMoxonGeometry(l1Mm, l2Mm, dMm, gMm);
  if (!geom.valid) {
    return { valid: false, fitness: -1e6, fbDb: 0, swr: 999, r: 0, x: 0, maxGain: -40 };
  }
  const { deck } = buildMoxonDeck(l1Mm, l2Mm, dMm, gMm, true, geom, freqMhz);
  const out = run(deck);
  if (out.error || !out.jobs || !out.jobs.length || !out.jobs[0].solutions.length) {
    return { valid: false, fitness: -1e6, fbDb: 0, swr: 999, r: 0, x: 0, maxGain: -40 };
  }
  const sol = out.jobs[0].solutions[0];
  const [r, x] = sol.sources[0].impedance;
  const swr = computeSwr(r, x);
  const pat = sol.patterns[0] ? sol.patterns[0].gainTotal : [-40, -40];
  const g0 = Math.max(-40, pat[0] ?? -40);
  const g180 = Math.max(-40, pat[1] ?? -40);
  const fbDb = Math.abs(g0 - g180);
  const maxGain = Math.max(g0, g180);
  const fitness = scoreObjective(fbDb, maxGain, swr, swrMax, objective);

  return { valid: true, fitness, fbDb, swr, r, x, maxGain, g0, g180, geom };
}

// =========================================================================
// 4D CMA-ES (Covariance Matrix Adaptation Evolution Strategy)
// =========================================================================
function randn() {
  let u = 0, v = 0;
  while (u === 0) u = Math.random();
  while (v === 0) v = Math.random();
  return Math.sqrt(-2.0 * Math.log(u)) * Math.cos(2.0 * Math.PI * v);
}

// Symmetric 4x4 Jacobi eigendecomposition: C = B * diag(D^2) * B^T
function eigenDecompSym(C) {
  const n = C.length;
  const A = C.map((row) => row.slice());
  const V = Array.from({ length: n }, (_, i) => Array.from({ length: n }, (_, j) => (i === j ? 1 : 0)));
  for (let iter = 0; iter < 50; iter++) {
    let p = 0, q = 1, maxOff = 0;
    for (let i = 0; i < n; i++) {
      for (let j = i + 1; j < n; j++) {
        const a = Math.abs(A[i][j]);
        if (a > maxOff) { maxOff = a; p = i; q = j; }
      }
    }
    if (maxOff < 1e-12) break;
    const tau = (A[q][q] - A[p][p]) / (2 * A[p][q]);
    const t = tau >= 0 ? 1 / (tau + Math.hypot(1, tau)) : -1 / (-tau + Math.hypot(1, tau));
    const c = 1 / Math.hypot(1, t);
    const s = t * c;
    const app = A[p][p], aqq = A[q][q], apq = A[p][q];
    A[p][p] = app - t * apq;
    A[q][q] = aqq + t * apq;
    A[p][q] = A[q][p] = 0;
    for (let k = 0; k < n; k++) {
      if (k !== p && k !== q) {
        const akp = A[k][p], akq = A[k][q];
        A[k][p] = A[p][k] = c * akp - s * akq;
        A[k][q] = A[q][k] = s * akp + c * akq;
      }
      const vkp = V[k][p], vkq = V[k][q];
      V[k][p] = c * vkp - s * vkq;
      V[k][q] = s * vkp + c * vkq;
    }
  }
  const D = Array.from({ length: n }, (_, i) => Math.sqrt(Math.max(1e-12, A[i][i])));
  return { B: V, D };
}

const BOUNDS = [
  [750, 1500],  // L1 (mm)
  [750, 1500],  // L2 (mm)
  [100, 1050],  // D  (mm)
  [2, 100],     // G  (mm)
];

function toNorm(vec, bounds = BOUNDS) {
  return vec.map((v, i) => (v - bounds[i][0]) / (bounds[i][1] - bounds[i][0]));
}

function fromNormFeasible(u, mode = "moxon") {
  if (mode === "two_elem") {
    const l1 = Math.round(BOUNDS[0][0] + Math.max(0, Math.min(1, u[0])) * (BOUNDS[0][1] - BOUNDS[0][0]));
    const l2 = Math.round(BOUNDS[1][0] + Math.max(0, Math.min(1, u[1])) * (BOUNDS[1][1] - BOUNDS[1][0]));
    const d  = Math.round(BOUNDS[2][0] + Math.max(0, Math.min(1, u[2])) * (BOUNDS[2][1] - BOUNDS[2][0]));
    return [l1, l2, d];
  }
  // Moxon: clamp normalized u to [0, 1], round to buildable 1 mm resolution, and clamp D into feasible Moxon range
  const l1 = Math.round(BOUNDS[0][0] + Math.max(0, Math.min(1, u[0])) * (BOUNDS[0][1] - BOUNDS[0][0]));
  const l2 = Math.round(BOUNDS[1][0] + Math.max(0, Math.min(1, u[1])) * (BOUNDS[1][1] - BOUNDS[1][0]));
  const g  = Math.round(BOUNDS[3][0] + Math.max(0, Math.min(1, u[3])) * (BOUNDS[3][1] - BOUNDS[3][0]));
  const rawD = Math.round(BOUNDS[2][0] + Math.max(0, Math.min(1, u[2])) * (BOUNDS[2][1] - BOUNDS[2][0]));
  const minD = Math.max(BOUNDS[2][0], Math.ceil(Math.abs(l1 - l2) / 2 + g));
  const maxD = Math.min(BOUNDS[2][1], Math.floor((l1 + l2) / 2 - MIN_A_MM + g));
  const d = minD <= maxD ? Math.max(minD, Math.min(maxD, rawD)) : rawD;
  return [l1, l2, d, g];
}

let optState = null;

function createCmaEsState(startVec, freqMhz, swrMax, mode = "moxon", objective = "fb") {
  const N = mode === "two_elem" ? 3 : 4;
  const bounds = mode === "two_elem" ? BOUNDS.slice(0, 3) : BOUNDS;
  const lambda = mode === "two_elem" ? 8 : 10;
  const mu = Math.floor(lambda / 2);
  const rawW = Array.from({ length: mu }, (_, i) => Math.log(mu + 0.5) - Math.log(i + 1));
  const sumW = rawW.reduce((a, b) => a + b, 0);
  const weights = rawW.map((w) => w / sumW);
  const mueff = 1 / weights.reduce((a, w) => a + w * w, 0);

  const cc = (4 + mueff / N) / (N + 4 + (2 * mueff) / N);
  const cs = (mueff + 2) / (N + mueff + 5);
  const c1 = 2 / ((N + 1.3) ** 2 + mueff);
  const cmu = Math.min(1 - c1, (2 * (mueff - 2 + 1 / mueff)) / ((N + 2) ** 2 + mueff));
  const damps = 1 + 2 * Math.max(0, Math.sqrt((mueff - 1) / (N + 1)) - 1) + cs;
  const chiN = Math.sqrt(N) * (1 - 1 / (4 * N) + 1 / (21 * N * N));

  const mean = toNorm(startVec.slice(0, N), bounds);
  const C = Array.from({ length: N }, (_, i) => Array.from({ length: N }, (_, j) => (i === j ? 1 : 0)));
  const B = C.map((r) => r.slice());
  const D = Array(N).fill(1);

  return {
    mode, objective, bounds, N, lambda, mu, weights, mueff, cc, cs, c1, cmu, damps, chiN,
    mean,
    sigma: 0.08,
    pc: Array(N).fill(0),
    ps: Array(N).fill(0),
    C, B, D,
    gen: 0,
    evals: 0,
    freqMhz,
    swrMax,
    best: null,
    running: false,
  };
}

function evalByMode(phys, st) {
  if (st.mode === "two_elem") {
    return evaluateTwoElemCandidate(phys[0], phys[1], phys[2], st.freqMhz, st.swrMax, st.objective);
  }
  return evaluateCandidate(phys[0], phys[1], phys[2], phys[3], st.freqMhz, st.swrMax, st.objective);
}

function stepCmaEsGeneration(st) {
  const { mode, bounds, N, lambda, mu, weights, mueff, cc, cs, c1, cmu, damps, chiN } = st;
  const pop = [];

  if (st.gen === 0) {
    const startPhys = fromNormFeasible(st.mean, mode);
    const ev0 = evalByMode(startPhys, st);
    st.evals++;
    if (ev0.valid) {
      st.best = { ...ev0, params: startPhys };
    }
  }

  for (let k = 0; k < lambda; k++) {
    const z = Array.from({ length: N }, () => randn());
    const y = Array(N).fill(0);
    for (let i = 0; i < N; i++) {
      let s = 0;
      for (let j = 0; j < N; j++) s += st.B[i][j] * st.D[j] * z[j];
      y[i] = s;
    }
    const u = st.mean.map((mi, i) => Math.max(0, Math.min(1, mi + st.sigma * y[i])));
    const phys = fromNormFeasible(u, mode);
    const ev = evalByMode(phys, st);
    st.evals++;
    const uFeas = toNorm(phys, bounds);
    pop.push({ u: uFeas, phys, ev });
  }

  pop.sort((a, b) => b.ev.fitness - a.ev.fitness);

  let improved = false;
  if (pop[0].ev.valid && (!st.best || pop[0].ev.fitness > st.best.fitness)) {
    st.best = { ...pop[0].ev, params: pop[0].phys };
    improved = true;
  }

  // Weighted recombination of top mu parents
  const oldMean = st.mean.slice();
  const newMean = Array(N).fill(0);
  for (let k = 0; k < mu; k++) {
    for (let i = 0; i < N; i++) newMean[i] += weights[k] * pop[k].u[i];
  }
  st.mean = newMean;

  // Compute y_w = (newMean - oldMean) / sigma
  const yw = newMean.map((v, i) => (v - oldMean[i]) / Math.max(1e-9, st.sigma));

  // C^{-1/2} * yw = B * diag(1/D) * B^T * yw
  const btYw = Array(N).fill(0);
  for (let j = 0; j < N; j++) {
    let s = 0;
    for (let i = 0; i < N; i++) s += st.B[i][j] * yw[i];
    btYw[j] = s / Math.max(1e-9, st.D[j]);
  }
  const invSqrtCYw = Array(N).fill(0);
  for (let i = 0; i < N; i++) {
    let s = 0;
    for (let j = 0; j < N; j++) s += st.B[i][j] * btYw[j];
    invSqrtCYw[i] = s;
  }

  // Update isotropic evolution path ps
  const csFactor = Math.sqrt(cs * (2 - cs) * mueff);
  for (let i = 0; i < N; i++) st.ps[i] = (1 - cs) * st.ps[i] + csFactor * invSqrtCYw[i];
  const psNorm = Math.hypot(...st.ps);

  // hsig indicator
  st.gen += 1;
  const hsig = psNorm / Math.sqrt(1 - Math.pow(1 - cs, 2 * st.gen)) / chiN < 1.4 + 2 / (N + 1) ? 1 : 0;

  // Update anisotropic evolution path pc
  const ccFactor = Math.sqrt(cc * (2 - cc) * mueff);
  for (let i = 0; i < N; i++) st.pc[i] = (1 - cc) * st.pc[i] + hsig * ccFactor * yw[i];

  // Update covariance matrix C
  const cOldScale = 1 - c1 - cmu + (1 - hsig) * c1 * cc * (2 - cc);
  for (let i = 0; i < N; i++) {
    for (let j = 0; j <= i; j++) {
      let rankMu = 0;
      for (let k = 0; k < mu; k++) {
        const dyi = (pop[k].u[i] - oldMean[i]) / Math.max(1e-9, st.sigma);
        const dyj = (pop[k].u[j] - oldMean[j]) / Math.max(1e-9, st.sigma);
        rankMu += weights[k] * dyi * dyj;
      }
      const val = cOldScale * st.C[i][j] + c1 * st.pc[i] * st.pc[j] + cmu * rankMu;
      st.C[i][j] = st.C[j][i] = val;
    }
  }

  // Adapt step-size sigma (clamp to avoid collapse or explosion)
  st.sigma = Math.max(0.002, Math.min(0.4, st.sigma * Math.exp((cs / damps) * (psNorm / chiN - 1))));

  // Eigendecomposition
  const eig = eigenDecompSym(st.C);
  st.B = eig.B;
  st.D = eig.D;

  return {
    objective: st.objective,
    gen: st.gen,
    evals: st.evals,
    sigma: st.sigma,
    improved,
    genBestFb: pop[0].ev.fbDb,
    genBestGain: pop[0].ev.maxGain,
    genBestSwr: pop[0].ev.swr,
    best: st.best,
  };
}

let optTimer = null;

function stopOptLoop() {
  if (optTimer !== null) {
    clearTimeout(optTimer);
    optTimer = null;
  }
  if (optState) optState.running = false;
}

async function runOptLoop() {
  if (!optState || !optState.running) return;
  try {
    await ensureInit();
    if (!optState || !optState.running) return;

    const step = stepCmaEsGeneration(optState);
    self.postMessage({ type: "opt_progress", ...step });

    if (optState.running) {
      optTimer = setTimeout(runOptLoop, 12);
    }
  } catch (err) {
    stopOptLoop();
    self.postMessage({ type: "opt_error", message: String(err && err.message ? err.message : err) });
  }
}

self.onmessage = async (ev) => {
  const msg = ev.data;

  // CMA-ES Optimizer commands
  if (msg.type === "opt_start") {
    stopOptLoop();
    const mode = msg.mode || "moxon";
    const objective = msg.objective || "fb";
    if (!optState || msg.fresh || optState.mode !== mode || optState.objective !== objective) {
      optState = createCmaEsState(msg.startVec, msg.freqMhz, msg.swrMax, mode, objective);
    } else {
      optState.freqMhz = msg.freqMhz;
      optState.swrMax = msg.swrMax;
    }
    optState.running = true;
    runOptLoop();
    return;
  }
  if (msg.type === "solve_two_elem") {
    try {
      await ensureInit();
      const { deck, drivenCenterIdx, passiveCenterIdx } = buildTwoElemDeck(msg.l1Mm, msg.l2Mm, msg.dMm, null);
      const t0 = performance.now();
      const out = run(deck);
      const elapsedMs = performance.now() - t0;
      if (out.error || !out.jobs || !out.jobs.length) {
        self.postMessage({ type: "two_elem_result", valid: false, error: out.error || "no solution" });
        return;
      }
      const sols = out.jobs[0].solutions;
      const nF = sols.length;
      const R = new Float32Array(nF), X = new Float32Array(nF);
      const I1M = new Float32Array(nF), I1P = new Float32Array(nF);
      const I2M = new Float32Array(nF), I2P = new Float32Array(nF);
      const PAT = new Float32Array(nF * NUM_PHIS);
      for (let fi = 0; fi < nF; fi++) {
        const s = sols[fi];
        const [r, x] = s.sources[0].impedance;
        R[fi] = r; X[fi] = x;
        const c1 = s.currents[drivenCenterIdx] || [0, 0];
        I1M[fi] = Math.hypot(c1[0], c1[1]) * 1000.0;
        I1P[fi] = (Math.atan2(c1[1], c1[0]) * 180.0) / Math.PI;
        const c2 = s.currents[passiveCenterIdx] || [0, 0];
        I2M[fi] = Math.hypot(c2[0], c2[1]) * 1000.0;
        I2P[fi] = (Math.atan2(c2[1], c2[0]) * 180.0) / Math.PI;
        const pat = s.patterns[0] ? s.patterns[0].gainTotal : [];
        const baseP = fi * NUM_PHIS;
        for (let pi = 0; pi < NUM_PHIS; pi++) PAT[baseP + pi] = Math.max(-40.0, pi < pat.length ? pat[pi] : -40.0);
      }
      self.postMessage(
        { type: "two_elem_result", valid: true, l1Mm: msg.l1Mm, l2Mm: msg.l2Mm, dMm: msg.dMm, deck, elapsedMs, R, X, I1M, I1P, I2M, I2P, PAT },
        [R.buffer, X.buffer, I1M.buffer, I1P.buffer, I2M.buffer, I2P.buffer, PAT.buffer]
      );
    } catch (err) {
      self.postMessage({ type: "two_elem_result", valid: false, error: String(err) });
    }
    return;
  }
  if (msg.type === "opt_pause") {
    stopOptLoop();
    self.postMessage({ type: "opt_paused" });
    return;
  }
  if (msg.type === "opt_reset") {
    stopOptLoop();
    optState = null;
    self.postMessage({ type: "opt_reset_done" });
    return;
  }

  // Standard full 31-freq x 25-angle Moxon solve
  const { reqId, l1Mm, l2Mm, dMm, gMm, passiveOn, key } = msg;
  try {
    const geom = solveMoxonGeometry(l1Mm, l2Mm, dMm, gMm);
    if (!geom.valid) {
      self.postMessage({ type: "solve_result", reqId, key, valid: false, geom });
      return;
    }

    await ensureInit();
    const { deck, drivenCenterIdx, passiveCenterIdx, nA, nB1, nB2 } = buildMoxonDeck(
      l1Mm, l2Mm, dMm, gMm, passiveOn, geom, null
    );

    const t0 = performance.now();
    const out = run(deck);
    const elapsedMs = performance.now() - t0;

    if (out.error || !out.jobs || !out.jobs.length) {
      self.postMessage({
        type: "solve_result",
        reqId,
        key,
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
        type: "solve_result",
        reqId,
        key,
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
      type: "solve_result",
      reqId,
      key,
      valid: false,
      geom: { valid: false, reason: String(err && err.message ? err.message : err) },
    });
  }
};
