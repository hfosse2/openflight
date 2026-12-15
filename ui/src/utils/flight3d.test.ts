import { describe, expect, it } from 'vitest';
import { FLIGHT_UNIT_PER_YARD, buildFlightPath } from './flight3d';

describe('buildFlightPath', () => {
  it('returns null for missing or empty traces', () => {
    expect(buildFlightPath(null)).toBeNull();
    expect(buildFlightPath(undefined)).toBeNull();
    expect(buildFlightPath([])).toBeNull();
  });

  it('maps golf axes (x downrange, y lateral, z height) to three.js Y-up', () => {
    const path = buildFlightPath([
      [0, 0, 0],
      [100, 2, 20],
    ]);

    expect(path).not.toBeNull();
    expect(path!.points[0]).toEqual([0, 0, 0]);
    // [x*s, z*s, y*s] — height becomes Y, lateral becomes Z.
    expect(path!.points[1]).toEqual([
      100 * FLIGHT_UNIT_PER_YARD,
      20 * FLIGHT_UNIT_PER_YARD,
      2 * FLIGHT_UNIT_PER_YARD,
    ]);
  });

  it('reports the apex, landing, and carry', () => {
    const path = buildFlightPath([
      [0, 0, 0],
      [60, 1, 45],
      [120, 2, 60],
      [180, 3, 40],
      [250, 4, 0],
    ]);

    expect(path!.apex).toEqual([120 * FLIGHT_UNIT_PER_YARD, 60 * FLIGHT_UNIT_PER_YARD, 2 * FLIGHT_UNIT_PER_YARD]);
    expect(path!.landing).toEqual([250 * FLIGHT_UNIT_PER_YARD, 0, 4 * FLIGHT_UNIT_PER_YARD]);
    expect(path!.carryYd).toBe(250);
  });

  it('handles a degenerate single-point trace', () => {
    const path = buildFlightPath([[0, 0, 0]]);

    expect(path!.points).toHaveLength(1);
    expect(path!.apex).toEqual([0, 0, 0]);
    expect(path!.landing).toEqual([0, 0, 0]);
    expect(path!.carryYd).toBe(0);
  });
});