import type { DrillCompletePayload, DrillDefinition, DrillResult } from '../stores/useDrillStore';

/** Hit count and average carry for a drill's results (pure, kiosk-side). */
export function drillSummary(results: DrillResult[]) {
  const hits = results.filter((result) => result.hit).length;
  const avgCarryYd =
    results.length > 0
      ? results.reduce((sum, result) => sum + result.carryYd, 0) / results.length
      : 0;
  return { hits, avgCarryYd };
}

/** Builds the completion summary the server persists to the session log. */
export function drillCompletePayload(
  drill: DrillDefinition,
  results: DrillResult[]
): DrillCompletePayload {
  return {
    club: drill.club,
    targetShots: drill.targetShots,
    carryMinYd: drill.carryMinYd,
    carryMaxYd: drill.carryMaxYd,
    hits: drillSummary(results).hits,
    results: results.map(({ timestamp, carryYd, hit }) => ({ timestamp, carryYd, hit })),
  };
}