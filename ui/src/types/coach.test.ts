import { afterEach, describe, expect, it } from 'vitest';
import { setActiveLocale } from '../i18n';
import type { Shot } from './shot';
import { buildCoachInsights } from './coach';

function makeShot(overrides: Partial<Shot> = {}): Shot {
  return {
    ball_speed_mph: 150,
    club_speed_mph: 103,
    smash_factor: 1.45,
    estimated_carry_yards: 250,
    carry_range: [240, 260],
    club: 'driver',
    timestamp: '2026-12-15T10:00:00Z',
    peak_magnitude: 100,
    launch_angle_vertical: 12,
    launch_angle_horizontal: 0,
    launch_angle_confidence: 0.8,
    angle_source: 'radar',
    club_angle_deg: null,
    club_path_deg: null,
    spin_axis_deg: 0,
    spin_rpm: 2500,
    spin_confidence: 0.9,
    spin_quality: 'high',
    spin_source: 'measured',
    carry_spin_adjusted: 250,
    lateral_yards: 0,
    total_yards: 275,
    ...overrides,
  } as Shot;
}

function manyShots(count: number, mutate?: (index: number, shot: Shot) => void): Shot[] {
  return Array.from({ length: count }, (_, index) => {
    const shot = makeShot({ shot_number: index + 1, timestamp: `2026-12-15T10:${String(index).padStart(2, '0')}:00Z` });
    mutate?.(index, shot);
    return shot;
  });
}

afterEach(() => {
  setActiveLocale('en');
});

describe('buildCoachInsights', () => {
  it('returns nothing without shots', () => {
    expect(buildCoachInsights([], 'imperial')).toEqual([]);
  });

  it('reports summary and best shot for a single shot, nothing else', () => {
    // Below MIN_FOR_TREND/MIN_FOR_SPREAD, only the unconditional insights fire.
    const insights = buildCoachInsights([makeShot()], 'imperial');
    expect(insights.map((insight) => insight.id)).toEqual(['summary', 'best']);
    expect(insights[0].text).toContain('Shots: 1');
  });

  it('stays at summary and best shot until four shots are recorded', () => {
    const insights = buildCoachInsights(manyShots(3), 'imperial');
    expect(insights.map((insight) => insight.id)).toEqual(['summary', 'best']);
  });

  it('produces the full insight set for a rich session', () => {
    const shots = manyShots(10, (index, shot) => {
      shot.carry_spin_adjusted = 250 + index * 2;
      shot.lateral_yards = 1.5;
    });
    const ids = buildCoachInsights(shots, 'imperial').map((insight) => insight.id);
    expect(ids).toEqual(['summary', 'trend', 'dispersion', 'direction', 'smash', 'spin', 'best']);
  });

  it('labels rising and falling carry trends', () => {
    const rising = manyShots(8, (index, shot) => {
      shot.carry_spin_adjusted = 200 + index * 5;
    });
    expect(buildCoachInsights(rising, 'imperial').some((i) => i.text.includes('warming up'))).toBe(true);

    const falling = manyShots(8, (index, shot) => {
      shot.carry_spin_adjusted = 300 - index * 5;
    });
    expect(buildCoachInsights(falling, 'imperial').some((i) => i.text.includes('fading'))).toBe(true);
  });

  it('classifies directional bias by mean lateral', () => {
    const right = manyShots(6, (_, shot) => {
      shot.lateral_yards = 4;
    });
    const direction = buildCoachInsights(right, 'imperial').find((i) => i.id === 'direction');
    expect(direction?.text).toContain('marked right finish');

    const straight = manyShots(6, (_, shot) => {
      shot.lateral_yards = 0.2;
    });
    expect(buildCoachInsights(straight, 'imperial').find((i) => i.id === 'direction')?.text).toContain('straight');
  });

  it('falls back through carry sources in order', () => {
    // No carry_spin_adjusted, no total_yards -> estimated_carry_yards.
    const shots = manyShots(6, (_, shot) => {
      shot.carry_spin_adjusted = null;
      shot.total_yards = null;
      shot.estimated_carry_yards = 220;
    });
    const summary = buildCoachInsights(shots, 'imperial')[0];
    expect(summary.text).toContain('avg carry 220 yd');
  });

  it('converts distances for the metric unit system', () => {
    const shots = manyShots(6);
    const metric = buildCoachInsights(shots, 'metric')[0];
    // 250 yd -> 229 m; the yards number must not leak through.
    expect(metric.text).toContain('avg carry 229 m');
    expect(metric.text).not.toContain('250 yd');
  });

  it('breaks down per club when more than one club is used', () => {
    const shots = manyShots(6, (index, shot) => {
      if (index >= 3) {
        shot.club = '7-iron';
        shot.ball_speed_mph = 120;
        shot.carry_spin_adjusted = 165;
      }
    });
    const clubs = buildCoachInsights(shots, 'imperial').find((i) => i.id === 'clubs');
    expect(clubs?.text).toContain('Per club');
    expect(clubs?.text).toContain('driver: 3 shots');
    expect(clubs?.text).toContain('7-iron: 3 shots');
  });

  it('translates insights for other locales', () => {
    setActiveLocale('es');
    const insights = buildCoachInsights(manyShots(6), 'imperial');
    expect(insights[0].text).toContain('Golpes: 6');
  });
});
