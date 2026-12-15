/**
 * What-if sandbox for mock mode — a compact port of `openflight.whatif` and
 * the drag + Magnus RK4 model in `src/openflight/ballistics.py`, so --mock
 * mode exercises the real UI flow with production-grade numbers instead of a
 * stub. Constants and integration mirror the Python sources; if the model
 * changes there, change it here too.
 */

const MPH_TO_MPS = 0.44704;
const MPS_TO_MPH = 1 / MPH_TO_MPS;
const M_TO_YD = 1.09361;

const BALL_MASS_KG = 0.04593;
const BALL_RADIUS_M = 0.02135;
const BALL_AREA_M2 = Math.PI * BALL_RADIUS_M ** 2;
const AIR_DENSITY_STD = 1.225;

const CD_POLY = [0.1304, 0.9287, -0.8259];
const CL_POLY = [0.0504, 1.2031, -1.149];
const SP_FIT_MAX = 0.75;
const SPIN_DECAY_RATE = 0.04;
const GRAVITY = 9.81;
const DT_SECONDS = 0.002;
const MAX_FLIGHT_SECONDS = 15.0;

const MAX_SWEEPS = 8;
const MAX_OFFSETS_PER_SWEEP = 100;

export interface WhatIfBase {
  ball_speed_mph: number;
  launch_angle_v: number;
  launch_angle_h: number;
  spin_rpm: number;
  spin_axis_deg: number;
}

export interface WhatIfRow {
  offset?: number;
  carry_yd: number;
  apex_yd: number;
  lateral_yd: number;
  total_yd: number;
  flight_s: number;
  landing_speed_mph: number;
  landing_angle_deg: number;
}

export interface WhatIfSweep {
  unit: string;
  label: string;
  results: WhatIfRow[];
}

export interface WhatIfReport {
  base: WhatIfBase;
  air_density: number;
  baseline: WhatIfRow;
  sweeps: Record<string, WhatIfSweep>;
}

export class MockWhatIfError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'MockWhatIfError';
  }
}

export const SWEEP_FIELDS: Record<string, { field: keyof WhatIfBase; unit: string; label: string }> = {
  spin: { field: 'spin_rpm', unit: 'rpm', label: 'Spin' },
  launch: { field: 'launch_angle_v', unit: 'deg', label: 'Vert launch' },
  hlaunch: { field: 'launch_angle_h', unit: 'deg', label: 'Horiz launch' },
  speed: { field: 'ball_speed_mph', unit: 'mph', label: 'Ball speed' },
  axis: { field: 'spin_axis_deg', unit: 'deg', label: 'Spin axis' },
};

const round1 = (value: number) => Math.round(value * 10) / 10;
const round2 = (value: number) => Math.round(value * 100) / 100;

function finite(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

function poly(coeffs: number[], sp: number): number {
  return coeffs[0] + coeffs[1] * sp + coeffs[2] * sp * sp;
}

type State = [number, number, number, number, number, number];

function derivatives(state: State, omega: number, axis: [number, number, number], airDensity: number): State {
  const [, , , vx, vy, vz] = state;
  const v = Math.sqrt(vx * vx + vy * vy + vz * vz);
  if (v < 1e-6) {
    return [vx, vy, vz, 0, 0, -GRAVITY];
  }
  const sp = (BALL_RADIUS_M * omega) / v;
  const cd = poly(CD_POLY, Math.min(sp, SP_FIT_MAX));
  const cl = sp <= 0 ? 0 : Math.max(0, poly(CL_POLY, Math.min(sp, SP_FIT_MAX)));

  const q = (0.5 * airDensity * v * v * BALL_AREA_M2) / BALL_MASS_KG;
  const dragA = cd * q;
  const liftA = cl * q;

  let ax = (-dragA * vx) / v;
  let ay = (-dragA * vy) / v;
  let az = (-dragA * vz) / v;

  const [ox, oy, oz] = axis;
  const cx = oy * vz - oz * vy;
  const cy = oz * vx - ox * vz;
  const cz = ox * vy - oy * vx;
  const cMag = Math.sqrt(cx * cx + cy * cy + cz * cz);
  if (cMag > 1e-6) {
    ax += (liftA * cx) / cMag;
    ay += (liftA * cy) / cMag;
    az += (liftA * cz) / cMag;
  }
  az -= GRAVITY;

  return [vx, vy, vz, ax, ay, az];
}

function rk4Step(state: State, omega: number, axis: [number, number, number], airDensity: number, dt: number): State {
  const half = 0.5 * dt;
  const [x, y, z, vx, vy, vz] = state;
  const k1 = derivatives(state, omega, axis, airDensity);
  const s2: State = [
    x + half * k1[0],
    y + half * k1[1],
    z + half * k1[2],
    vx + half * k1[3],
    vy + half * k1[4],
    vz + half * k1[5],
  ];
  const k2 = derivatives(s2, omega, axis, airDensity);
  const s3: State = [
    x + half * k2[0],
    y + half * k2[1],
    z + half * k2[2],
    vx + half * k2[3],
    vy + half * k2[4],
    vz + half * k2[5],
  ];
  const k3 = derivatives(s3, omega, axis, airDensity);
  const s4: State = [x + dt * k3[0], y + dt * k3[1], z + dt * k3[2], vx + dt * k3[3], vy + dt * k3[4], vz + dt * k3[5]];
  const k4 = derivatives(s4, omega, axis, airDensity);
  const w = dt / 6;
  return [
    x + w * (k1[0] + 2 * k2[0] + 2 * k3[0] + k4[0]),
    y + w * (k1[1] + 2 * k2[1] + 2 * k3[1] + k4[1]),
    z + w * (k1[2] + 2 * k2[2] + 2 * k3[2] + k4[2]),
    vx + w * (k1[3] + 2 * k2[3] + 2 * k3[3] + k4[3]),
    vy + w * (k1[4] + 2 * k2[4] + 2 * k3[4] + k4[4]),
    vz + w * (k1[5] + 2 * k2[5] + 2 * k3[5] + k4[5]),
  ];
}

function simulate(base: WhatIfBase, airDensity: number): WhatIfRow {
  const v0 = base.ball_speed_mph * MPH_TO_MPS;
  const laV = (base.launch_angle_v * Math.PI) / 180;
  const laH = (base.launch_angle_h * Math.PI) / 180;
  const vx = v0 * Math.cos(laV) * Math.cos(laH);
  const vy = v0 * Math.cos(laV) * Math.sin(laH);
  const vz = v0 * Math.sin(laV);

  const axisRad = (base.spin_axis_deg * Math.PI) / 180;
  const axis: [number, number, number] = [0, -Math.cos(axisRad), Math.sin(axisRad)];

  let omega = (base.spin_rpm * 2 * Math.PI) / 60;
  let state: State = [0, 0, 0, vx, vy, vz];
  let t = 0;
  let maxZ = 0;
  const dt = DT_SECONDS;

  while (t < MAX_FLIGHT_SECONDS) {
    const newState = rk4Step(state, omega, axis, airDensity, dt);
    t += dt;
    omega *= Math.exp(-SPIN_DECAY_RATE * dt);

    const z = newState[2];
    if (z > maxZ) maxZ = z;

    if (z <= 0 && t > dt) {
      const prevZ = state[2];
      const denom = prevZ - z;
      const frac = Math.abs(denom) > 1e-9 ? prevZ / denom : 0;
      const tHit = t - dt + frac * dt;
      const final: State = state.map((s, i) => s + frac * (newState[i] - s)) as State;
      const vFinal = Math.sqrt(final[3] ** 2 + final[4] ** 2 + final[5] ** 2);
      const landingAngle = (Math.atan2(-final[5], Math.sqrt(final[3] ** 2 + final[4] ** 2)) * 180) / Math.PI;
      const carryYd = final[0] * M_TO_YD;
      const rollout = Math.max(0, 30 * Math.cos((landingAngle * Math.PI) / 180));
      return {
        carry_yd: round1(carryYd),
        apex_yd: round1(maxZ * M_TO_YD),
        lateral_yd: round1(final[1] * M_TO_YD),
        total_yd: round1(carryYd + rollout),
        flight_s: round2(tHit),
        landing_speed_mph: round1(vFinal * MPS_TO_MPH),
        landing_angle_deg: round1(landingAngle),
      };
    }

    state = newState;
  }

  // Flight did not terminate — best-effort state, same as the Python model.
  const vFinal = Math.sqrt(state[3] ** 2 + state[4] ** 2 + state[5] ** 2);
  const landingAngle = (Math.atan2(-state[5], Math.sqrt(state[3] ** 2 + state[4] ** 2)) * 180) / Math.PI;
  const carryYd = state[0] * M_TO_YD;
  const rollout = Math.max(0, 30 * Math.cos((landingAngle * Math.PI) / 180));
  return {
    carry_yd: round1(carryYd),
    apex_yd: round1(maxZ * M_TO_YD),
    lateral_yd: round1(state[1] * M_TO_YD),
    total_yd: round1(carryYd + rollout),
    flight_s: round2(t),
    landing_speed_mph: round1(vFinal * MPS_TO_MPH),
    landing_angle_deg: round1(landingAngle),
  };
}

function sweepOffsets(low: number, high: number, step: number): number[] {
  if (!finite(step) || step <= 0) {
    throw new MockWhatIfError('Sweep step must be a positive number.');
  }
  if (!finite(low) || !finite(high)) {
    throw new MockWhatIfError('Sweep range must be numbers.');
  }
  if (low > high) [low, high] = [high, low];
  const offsets: number[] = [];
  let value = low;
  while (value <= high + 1e-9) {
    offsets.push(Math.round(value * 1e6) / 1e6);
    value += step;
  }
  if (offsets.length > MAX_OFFSETS_PER_SWEEP) {
    throw new MockWhatIfError(`A sweep may not exceed ${MAX_OFFSETS_PER_SWEEP} points.`);
  }
  return offsets;
}

function requireNumber(data: Record<string, unknown>, key: string): number {
  const value = data[key];
  if (!finite(value)) {
    throw new MockWhatIfError(`Missing or invalid base value '${key}'.`);
  }
  return value;
}

export function reportFromPayload(payload: unknown): WhatIfReport {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
    throw new MockWhatIfError('Expected a JSON object.');
  }
  const body = payload as Record<string, unknown>;

  const baseData = body.base;
  if (!baseData || typeof baseData !== 'object' || Array.isArray(baseData)) {
    throw new MockWhatIfError('Base conditions must be a JSON object.');
  }
  const baseRaw = baseData as Record<string, unknown>;
  const base: WhatIfBase = {
    ball_speed_mph: requireNumber(baseRaw, 'ball_speed_mph'),
    launch_angle_v: requireNumber(baseRaw, 'launch_angle_v'),
    spin_rpm: requireNumber(baseRaw, 'spin_rpm'),
    launch_angle_h: finite(baseRaw.launch_angle_h) ? baseRaw.launch_angle_h : 0,
    spin_axis_deg: finite(baseRaw.spin_axis_deg) ? baseRaw.spin_axis_deg : 0,
  };
  if (base.ball_speed_mph <= 0) {
    throw new MockWhatIfError('Ball speed must be a positive number.');
  }
  if (base.spin_rpm < 0) {
    throw new MockWhatIfError('Spin must be a non-negative number.');
  }

  const sweeps = body.sweeps ?? [];
  if (!Array.isArray(sweeps)) {
    throw new MockWhatIfError('Sweeps must be a list of [param, from, to, step].');
  }
  if (sweeps.length > MAX_SWEEPS) {
    throw new MockWhatIfError(`At most ${MAX_SWEEPS} sweeps per request.`);
  }
  const airDensity = body.air_density ?? AIR_DENSITY_STD;
  if (!finite(airDensity) || airDensity <= 0) {
    throw new MockWhatIfError('Air density must be a positive number.');
  }

  const baseline = simulate(base, airDensity);
  const report: WhatIfReport = {
    base,
    air_density: airDensity,
    baseline,
    sweeps: {},
  };

  for (const spec of sweeps) {
    if (!Array.isArray(spec) || spec.length !== 4) {
      throw new MockWhatIfError('Each sweep needs four values: param, from, to, step.');
    }
    const param = String(spec[0]);
    const sweep = SWEEP_FIELDS[param];
    if (!sweep) {
      throw new MockWhatIfError(
        `Unknown sweep parameter '${param}'. Choose one of: ${Object.keys(SWEEP_FIELDS).join(', ')}`
      );
    }
    const offsets = sweepOffsets(Number(spec[1]), Number(spec[2]), Number(spec[3]));
    const results: WhatIfRow[] = offsets.map((offset) => ({
      offset,
      ...simulate({ ...base, [sweep.field]: base[sweep.field] + offset }, airDensity),
    }));
    report.sweeps[param] = { unit: sweep.unit, label: sweep.label, results };
  }

  return report;
}
