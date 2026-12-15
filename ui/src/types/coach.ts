/**
 * Session coach — data-backed patterns over the shots in the store.
 *
 * The TypeScript twin of `scripts/analysis/session_coach.py` (which reads
 * session files offline). Same observations, same honesty rules: an insight
 * without enough data is omitted rather than guessed, and every insight
 * prints the numbers it came from.
 */

import { t } from '../i18n';
import {
  convertDistanceFromYards,
  formatDistance,
  formatSpeed,
  getDistanceUnit,
  getSpeedUnit,
  type UnitSystem,
} from '../utils/units';
import type { Shot } from './shot';

/** Minimum shots with a value before an insight is reported. */
const MIN_FOR_TREND = 4;
const MIN_FOR_SPREAD = 4;
/** Yard-per-shot slope beyond which a trend counts as rising/falling. */
const TREND_SLOPE_YD = 0.5;

type BiasKey =
  | 'coach.biasStraight'
  | 'coach.biasSlightLeft'
  | 'coach.biasSlightRight'
  | 'coach.biasMarkedLeft'
  | 'coach.biasMarkedRight';

export interface CoachInsight {
  id: string;
  text: string;
}

interface NumericShot {
  shotNumber: number | null;
  club: string | null;
  ballSpeed: number | null;
  smash: number | null;
  launchH: number | null;
  spin: number | null;
  carry: number | null;
  lateral: number | null;
}

function carryOf(shot: Shot): number | null {
  return shot.carry_spin_adjusted ?? shot.total_yards ?? shot.estimated_carry_yards ?? null;
}

function toRecords(shots: Shot[]): NumericShot[] {
  return shots.map((shot) => ({
    shotNumber: shot.shot_number ?? null,
    club: shot.club || null,
    ballSpeed: shot.ball_speed_mph ?? null,
    smash: shot.smash_factor ?? null,
    launchH: shot.launch_angle_horizontal ?? null,
    spin: shot.spin_rpm ?? null,
    carry: carryOf(shot),
    lateral: shot.lateral_yards ?? null,
  }));
}

function values(records: NumericShot[], key: keyof NumericShot): number[] {
  return records
    .map((record) => record[key])
    .filter((value): value is number => typeof value === 'number' && Number.isFinite(value));
}

function mean(list: number[]): number {
  return list.reduce((sum, value) => sum + value, 0) / list.length;
}

function stdev(list: number[]): number {
  if (list.length < 2) return 0;
  const avg = mean(list);
  return Math.sqrt(list.reduce((sum, value) => sum + (value - avg) ** 2, 0) / (list.length - 1));
}

/** Least-squares slope, or null when undefined. */
function slope(xs: number[], ys: number[]): number | null {
  const n = xs.length;
  if (n < 2) return null;
  const meanX = mean(xs);
  const meanY = mean(ys);
  const denom = xs.reduce((sum, x) => sum + (x - meanX) ** 2, 0);
  if (denom === 0) return null;
  const numer = xs.reduce((sum, x, i) => sum + (x - meanX) * (ys[i] - meanY), 0);
  return numer / denom;
}

export function buildCoachInsights(shots: Shot[], unitSystem: UnitSystem): CoachInsight[] {
  const insights: CoachInsight[] = [];
  if (shots.length === 0) return insights;

  const records = toRecords(shots);
  const distanceUnit = getDistanceUnit(unitSystem);
  const speedUnit = getSpeedUnit(unitSystem);
  const dist = (yards: number, digits = 0) => formatDistance(yards, unitSystem, digits);

  // --- Summary ---------------------------------------------------------
  const clubs = [...new Set(records.map((r) => r.club).filter((club): club is string => club !== null))].sort();
  const summaryParts: string[] = [t('coach.shotsCount', { count: String(shots.length) })];
  if (clubs.length > 0) {
    summaryParts.push(t('coach.clubsList', { clubs: clubs.join(', ') }));
  }
  const ballSpeeds = values(records, 'ballSpeed');
  if (ballSpeeds.length > 0) {
    summaryParts.push(
      t('coach.avgBallSpeed', { value: formatSpeed(mean(ballSpeeds), unitSystem, 1), unit: speedUnit })
    );
  }
  const carries = values(records, 'carry');
  if (carries.length > 0) {
    summaryParts.push(t('coach.avgCarry', { value: dist(mean(carries)), unit: distanceUnit }));
  }
  insights.push({ id: 'summary', text: summaryParts.join(' · ') });

  // --- Carry trend (warm-up vs fatigue) ---------------------------------
  const carryShots = records.filter((record) => record.carry !== null);
  if (carryShots.length >= MIN_FOR_TREND) {
    const xs = carryShots.map((_, index) => index);
    const ys = carryShots.map((record) => record.carry as number);
    const slopeYd = slope(xs, ys);
    if (slopeYd !== null) {
      const half = Math.floor(carryShots.length / 2);
      const firstHalf = ys.slice(0, half);
      const secondHalf = ys.slice(half);
      const direction =
        slopeYd > TREND_SLOPE_YD
          ? t('coach.trendRising')
          : slopeYd < -TREND_SLOPE_YD
            ? t('coach.trendFalling')
            : t('coach.trendStable');
      const slopeDisplay = convertDistanceFromYards(slopeYd, unitSystem);
      insights.push({
        id: 'trend',
        text: t('coach.carryTrend', {
          slope: slopeDisplay.toFixed(2),
          unit: distanceUnit,
          direction,
          first: dist(mean(firstHalf)),
          second: dist(mean(secondHalf)),
        }),
      });
    }
  }

  // --- Dispersion --------------------------------------------------------
  if (carries.length >= MIN_FOR_SPREAD) {
    insights.push({
      id: 'dispersion',
      text: t('coach.dispersion', {
        spread: dist(stdev(carries), 1),
        unit: distanceUnit,
        min: dist(Math.min(...carries)),
        max: dist(Math.max(...carries)),
      }),
    });
  }

  // --- Directional bias ----------------------------------------------------
  const laterals = values(records, 'lateral');
  if (laterals.length >= MIN_FOR_SPREAD) {
    const meanLateral = mean(laterals);
    let tendencyKey: BiasKey = 'coach.biasStraight';
    if (Math.abs(meanLateral) >= 1) {
      const right = meanLateral > 0;
      tendencyKey =
        Math.abs(meanLateral) < 3
          ? right
            ? 'coach.biasSlightRight'
            : 'coach.biasSlightLeft'
          : right
            ? 'coach.biasMarkedRight'
            : 'coach.biasMarkedLeft';
    }
    const launchH = values(records, 'launchH');
    insights.push({
      id: 'direction',
      text: t('coach.direction', {
        lateral: `${meanLateral >= 0 ? '+' : ''}${dist(meanLateral, 1)}`,
        unit: distanceUnit,
        tendency: t(tendencyKey),
        launchNote: launchH.length > 0 ? t('coach.launchNote', { value: mean(launchH).toFixed(1) }) : '',
      }),
    });
  }

  // --- Smash consistency ---------------------------------------------------
  const smashes = values(records, 'smash');
  if (smashes.length >= MIN_FOR_SPREAD) {
    insights.push({
      id: 'smash',
      text: t('coach.smash', {
        value: mean(smashes).toFixed(2),
        min: Math.min(...smashes).toFixed(2),
        max: Math.max(...smashes).toFixed(2),
      }),
    });
  }

  // --- Spin consistency ------------------------------------------------------
  const spins = values(records, 'spin');
  if (spins.length >= MIN_FOR_SPREAD) {
    insights.push({
      id: 'spin',
      text: t('coach.spin', { value: String(Math.round(mean(spins))) }),
    });
  }

  // --- Best shot -------------------------------------------------------------
  if (carryShots.length > 0) {
    const best = carryShots.reduce((a, b) => ((a.carry as number) >= (b.carry as number) ? a : b));
    insights.push({
      id: 'best',
      text: t('coach.bestShot', {
        number: String(best.shotNumber ?? '—'),
        club: best.club ?? '—',
        carry: dist(best.carry as number),
        unit: distanceUnit,
      }),
    });
  }

  // --- Per-club breakdown -------------------------------------------------------
  const byClub = new Map<string, NumericShot[]>();
  for (const record of records) {
    if (record.club === null) continue;
    const list = byClub.get(record.club) ?? [];
    list.push(record);
    byClub.set(record.club, list);
  }
  if (byClub.size > 1) {
    const lines = [t('coach.perClub')];
    for (const [club, clubShots] of [...byClub.entries()].sort(([a], [b]) => a.localeCompare(b))) {
      const clubCarries = values(clubShots, 'carry');
      const clubBalls = values(clubShots, 'ballSpeed');
      lines.push(
        t('coach.clubLine', {
          club,
          count: String(clubShots.length),
          carryNote:
            clubCarries.length > 0
              ? t('coach.clubCarryNote', { value: dist(mean(clubCarries)), unit: distanceUnit })
              : '',
          ballNote:
            clubBalls.length > 0
              ? t('coach.clubBallNote', { value: formatSpeed(mean(clubBalls), unitSystem, 1), unit: speedUnit })
              : '',
        })
      );
    }
    insights.push({ id: 'clubs', text: lines.join('\n') });
  }

  return insights;
}
