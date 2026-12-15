/**
 * Pure mapping from the persisted `trajectory_3d` shot field to 3D scene
 * data. The server stores [[x_yd, y_yd, z_yd], ...] with x = downrange,
 * y = lateral, z = height; three.js is Y-up, so the scene mapping is
 * [downrange, height, lateral].
 */
export interface FlightPath3D {
  /** Scene-unit points, Y-up: [downrange, height, lateral]. */
  points: Array<[number, number, number]>;
  apex: [number, number, number];
  landing: [number, number, number];
  /** Final downrange distance in yards. */
  carryYd: number;
}

/** Scene units per yard: a 250-yard flight spans ~12.5 units. */
export const FLIGHT_UNIT_PER_YARD = 0.05;

export function buildFlightPath(trace: Array<[number, number, number]> | null | undefined): FlightPath3D | null {
  if (!trace || trace.length === 0) return null;

  const scale = FLIGHT_UNIT_PER_YARD;
  const points = trace.map(([x, y, z]) => [x * scale, z * scale, y * scale] as [number, number, number]);

  let apexIndex = 0;
  for (let i = 1; i < points.length; i += 1) {
    if (points[i][1] > points[apexIndex][1]) apexIndex = i;
  }

  const landing = points[points.length - 1];
  return {
    points,
    apex: points[apexIndex],
    landing,
    carryYd: trace[trace.length - 1][0],
  };
}