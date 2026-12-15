/**
 * REST client for the /api/whatif sandbox (openflight.whatif on the server).
 *
 * The server owns the physics; this module only validates the response shape
 * so a malformed payload can never reach the UI as a crash.
 */

import { getServerOrigin } from '../utils/serverOrigin';

/** Base launch conditions, in the server's field names. */
export interface WhatIfBase {
  ball_speed_mph: number;
  launch_angle_v: number;
  launch_angle_h: number;
  spin_rpm: number;
  spin_axis_deg: number;
}

/** One sweep request: [param, from, to, step] — offsets from the base shot. */
export type WhatIfSweepSpec = [string, number, number, number];

/** One simulated flight, distances in yards (the UI converts for display). */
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

export class WhatIfRequestError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'WhatIfRequestError';
  }
}

function isRow(value: unknown): value is WhatIfRow {
  if (!value || typeof value !== 'object') return false;
  const row = value as Record<string, unknown>;
  return (
    typeof row.carry_yd === 'number' &&
    typeof row.apex_yd === 'number' &&
    typeof row.lateral_yd === 'number' &&
    typeof row.total_yd === 'number' &&
    typeof row.flight_s === 'number'
  );
}

function isReport(value: unknown): value is WhatIfReport {
  if (!value || typeof value !== 'object') return false;
  const report = value as Record<string, unknown>;
  if (!isRow(report.baseline) || typeof report.air_density !== 'number') return false;
  const sweeps = report.sweeps;
  if (!sweeps || typeof sweeps !== 'object') return false;
  return Object.values(sweeps as Record<string, unknown>).every(
    (sweep) =>
      !!sweep &&
      typeof sweep === 'object' &&
      typeof (sweep as { unit?: unknown }).unit === 'string' &&
      Array.isArray((sweep as { results?: unknown }).results) &&
      (sweep as { results: unknown[] }).results.every(isRow)
  );
}

export async function runWhatIf(
  base: WhatIfBase,
  sweeps: WhatIfSweepSpec[],
  airDensity?: number,
  signal?: AbortSignal
): Promise<WhatIfReport> {
  const origin = getServerOrigin();
  let response: Response;
  try {
    response = await fetch(`${origin}/api/whatif`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ base, sweeps, ...(airDensity === undefined ? {} : { air_density: airDensity }) }),
      signal,
    });
  } catch (error) {
    if (error && typeof error === 'object' && (error as { name?: unknown }).name === 'AbortError') {
      throw error;
    }
    throw new WhatIfRequestError('Could not reach the what-if service');
  }

  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const message =
      payload && typeof payload === 'object' && typeof (payload as { error?: unknown }).error === 'string'
        ? (payload as { error: string }).error
        : 'What-if simulation failed';
    throw new WhatIfRequestError(message);
  }
  if (!isReport(payload)) {
    throw new WhatIfRequestError('The what-if response was incomplete');
  }

  return payload;
}
