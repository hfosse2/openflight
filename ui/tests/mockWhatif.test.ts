/**
 * The mock-server what-if port must agree with the Python model
 * (openflight.whatif / openflight.ballistics). Golden values below were
 * produced by `uv run python` against the real engine for base
 * (150 mph, 12°, 2500 rpm); the RK4 port should match within rounding.
 */

import { describe, expect, it } from 'vitest';
import { MockWhatIfError, reportFromPayload } from '../mock-server/whatif.js';

const BASE = {
  ball_speed_mph: 150,
  launch_angle_v: 12,
  launch_angle_h: 0,
  spin_rpm: 2500,
  spin_axis_deg: 0,
};

describe('mock-server whatif port', () => {
  it('matches the Python baseline within rounding', () => {
    const report = reportFromPayload({ base: BASE });
    const baseline = report.baseline;
    expect(Math.abs(baseline.carry_yd - 244.6)).toBeLessThanOrEqual(0.15);
    expect(Math.abs(baseline.apex_yd - 27.2)).toBeLessThanOrEqual(0.15);
    expect(Math.abs(baseline.total_yd - 269.3)).toBeLessThanOrEqual(0.15);
    expect(Math.abs(baseline.flight_s - 6.12)).toBeLessThanOrEqual(0.02);
    expect(Math.abs(baseline.landing_speed_mph - 64.3)).toBeLessThanOrEqual(0.15);
  });

  it('matches the Python spin sweep within rounding', () => {
    const report = reportFromPayload({ base: BASE, sweeps: [['spin', -500, 500, 250]] });
    const results = report.sweeps.spin.results;
    expect(results).toHaveLength(5);
    expect(Math.abs(results[0].carry_yd - 243.8)).toBeLessThanOrEqual(0.15);
    expect(Math.abs(results[0].apex_yd - 24.2)).toBeLessThanOrEqual(0.15);
    expect(Math.abs(results[4].carry_yd - 242.7)).toBeLessThanOrEqual(0.15);
    expect(Math.abs(results[4].apex_yd - 29.9)).toBeLessThanOrEqual(0.15);
  });

  it('a zero offset reproduces the baseline', () => {
    const report = reportFromPayload({ base: BASE, sweeps: [['launch', 0, 0, 1]] });
    const { offset, ...row } = report.sweeps.launch.results[0];
    expect(offset).toBe(0);
    expect(row).toEqual(report.baseline);
  });

  it('rejects malformed requests', () => {
    expect(() => reportFromPayload(null)).toThrow(MockWhatIfError);
    expect(() => reportFromPayload({})).toThrow(MockWhatIfError);
    expect(() => reportFromPayload({ base: { ball_speed_mph: 150 } })).toThrow(MockWhatIfError);
    expect(() => reportFromPayload({ base: BASE, sweeps: [['bogus', 0, 10, 1]] })).toThrow(MockWhatIfError);
    expect(() => reportFromPayload({ base: BASE, sweeps: [['spin', 0, 10]] })).toThrow(MockWhatIfError);
    expect(() => reportFromPayload({ base: BASE, sweeps: [['spin', 0, 1e6, 1]] })).toThrow(MockWhatIfError);
    expect(() => reportFromPayload({ base: BASE, air_density: -1 })).toThrow(MockWhatIfError);
  });
});
