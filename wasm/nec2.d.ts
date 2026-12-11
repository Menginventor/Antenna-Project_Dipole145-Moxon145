/* tslint:disable */
/* eslint-disable */

/** A complex number: real and imaginary part. */
export type Complex = [number, number];

export interface RunOptions {
    /** Refuse a structure with more equations (one for a segment, two for a patch). */
    maxEquations?: number;
    /** What to do when wires occupy the same space. The default is "warn". */
    overlap?: "warn" | "error" | "off";
}

export interface Output {
    /** The report, in the layout of the NEC-2 output file. */
    report: string;
    /** The message of the error that stopped the run, or null. */
    error: string | null;
    /** The warnings of the report. */
    warnings: string[];
    /** One entry for every job of the deck: one, unless the deck uses NX cards. */
    jobs: Job[];
}

export interface Job {
    segments: Segment[];
    /** One solution for every frequency of a sweep and every direction of an incident wave. */
    solutions: Solution[];
}

/** A segment of the structure: coordinates and radius in metres. */
export interface Segment {
    tag: number;
    end1: [number, number, number];
    end2: [number, number, number];
    radius: number;
}

export interface Solution {
    /** Frequency in MHz. */
    frequency: number;
    /** For a plane wave: theta, phi and the polarization angle eta, in degrees. */
    incidentWave: [number, number, number] | null;
    sources: Port[];
    networkPorts: Port[];
    /** Current at the centre of every segment, in amperes. */
    currents: Complex[];
    /** Power in watts, for voltage sources. */
    power: { input: number; radiated: number; structureLoss: number; networkLoss: number } | null;
    patterns: Pattern[];
}

/** Voltage, current and power at a source or at a port of a network. */
export interface Port {
    tag: number;
    /** Number of the segment, from 1. */
    segment: number;
    voltage: Complex;
    current: Complex;
    impedance: Complex;
    admittance: Complex;
    /** Watts. */
    power: number;
}

/**
 * A far-field pattern by columns: entry i of every array belongs to
 * direction i. Angles are in degrees, gains in dB (-999.99 where there is no
 * field), fields in volts per metre.
 */
export interface Pattern {
    theta: number[];
    phi: number[];
    gainTotal: number[];
    gainVertical: number[];
    gainHorizontal: number[];
    gainMajor: number[];
    gainMinor: number[];
    axialRatio: number[];
    tilt: number[];
    /** "", "LINEAR", "RIGHT" or "LEFT". */
    sense: string[];
    eThetaMagnitude: number[];
    eThetaPhase: number[];
    ePhiMagnitude: number[];
    ePhiPhase: number[];
    /** The average power gain, if the RP card asked for it and it is defined. */
    averageGain: number | null;
}



/**
 * Runs a deck of NEC cards. An error of the deck does not throw: it is in
 * `error` of the result, with the report up to it.
 */
export function run(deck: string): Output;

/**
 * Runs a deck of NEC cards with options.
 */
export function runWith(deck: string, options: RunOptions): Output;

/**
 * The version of the package.
 */
export function version(): string;

export type InitInput = RequestInfo | URL | Response | BufferSource | WebAssembly.Module;

export interface InitOutput {
    readonly memory: WebAssembly.Memory;
    readonly run: (a: number, b: number) => [number, number, number];
    readonly runWith: (a: number, b: number, c: any) => [number, number, number];
    readonly version: () => [number, number];
    readonly __wbindgen_malloc: (a: number, b: number) => number;
    readonly __wbindgen_realloc: (a: number, b: number, c: number, d: number) => number;
    readonly __wbindgen_free: (a: number, b: number, c: number) => void;
    readonly __wbindgen_externrefs: WebAssembly.Table;
    readonly __externref_table_dealloc: (a: number) => void;
    readonly __wbindgen_start: () => void;
}

export type SyncInitInput = BufferSource | WebAssembly.Module;

/**
 * Instantiates the given `module`, which can either be bytes or
 * a precompiled `WebAssembly.Module`.
 *
 * @param {{ module: SyncInitInput }} module - Passing `SyncInitInput` directly is deprecated.
 *
 * @returns {InitOutput}
 */
export function initSync(module: { module: SyncInitInput } | SyncInitInput): InitOutput;

/**
 * If `module_or_path` is {RequestInfo} or {URL}, makes a request and
 * for everything else, calls `WebAssembly.instantiate` directly.
 *
 * @param {{ module_or_path: InitInput | Promise<InitInput> }} module_or_path - Passing `InitInput` directly is deprecated.
 *
 * @returns {Promise<InitOutput>}
 */
export default function __wbg_init (module_or_path?: { module_or_path: InitInput | Promise<InitInput> } | InitInput | Promise<InitInput>): Promise<InitOutput>;
