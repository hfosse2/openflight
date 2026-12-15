import { describe, expect, it } from 'vitest';
import { FLIGHT_UNIT_PER_YARD, buildFlightPath, flightMarkerSegment } from './flight3d';

describe('flightMarkerSegment', () => {
  it('clamps the negative first frame instead of indexing before the path', () => {
    // A rAF timestamp can precede the loop start by a few ms; that used to
    // produce points[-1] and kill the render loop before its first paint.
    expect(flightMarkerSegment(80, -0.05, 3)).toEqual({ from: 0, to: 1, blend: 0 });
    expect(flightMarkerSegment(80, 0, 3)).toEqual({ from: 0, to: 1, blend: 0 });
  });

  it('interpolates inside the loop and wraps at the boundary', () => {
    expect(flightMarkerSegment(80, 1.5, 3)).toEqual({ from: 39, to: 40, blend: 0.5 });
    expect(flightMarkerSegment(80, 3.0, 3)).toEqual({ from: 0, to: 1, blend: 0 });
    expect(flightMarkerSegment(80, 4.5, 3)).toEqual({ from: 39, to: 40, blend: 0.5 });
  });

  it('keeps a degenerate single-point path static', () => {
    expect(flightMarkerSegment(1, 1.0, 3)).toEqual({ from: 0, to: 0, blend: 0 });
  });

  it('never leaves the blend outside [0, 1) or the segment inside the path', () => {
    for (let elapsed = 0; elapsed < 10; elapsed += 0.013) {
      const { from, to, blend } = flightMarkerSegment(80, elapsed, 3);
      expect(blend).toBeGreaterThanOrEqual(0);
      expect(blend).toBeLessThan(1);
      expect(from).toBeGreaterThanOrEqual(0);
      expect(to).toBeLessThanOrEqual(79);
    }
  });
});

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