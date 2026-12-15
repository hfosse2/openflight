import { describe, expect, it } from 'vitest';
import type { Shot } from './shot';
import { computeDispersion, excludeShotsByProfile, filterShotsByProfile } from './shot';

describe('filterShotsByProfile', () => {
  const shotWith = (profileId: string | undefined): Shot => ({ profile_id: profileId, ball_speed_mph: 100 }) as Shot;

  it('keeps only shots stamped with the given profile id', () => {
    const shots = [shotWith('aaa'), shotWith('bbb'), shotWith('aaa')];

    expect(filterShotsByProfile(shots, 'aaa')).toHaveLength(2);
  });

  it('matches exactly, without folding case', () => {
    const shots = [shotWith('AAA'), shotWith('aaa')];

    expect(filterShotsByProfile(shots, 'aaa')).toEqual([shots[1]]);
  });

  it('excludes unstamped shots from every profile', () => {
    const shots = [shotWith(undefined), shotWith('')];

    expect(filterShotsByProfile(shots, 'aaa')).toEqual([]);
    expect(filterShotsByProfile(shots, 'bbb')).toEqual([]);
  });

  it('returns nothing for a blank profile id', () => {
    const shots = [shotWith('aaa'), shotWith(undefined)];

    expect(filterShotsByProfile(shots, '')).toEqual([]);
  });
});

describe('excludeShotsByProfile', () => {
  const shotWith = (profileId: string | undefined): Shot => ({ profile_id: profileId, ball_speed_mph: 100 }) as Shot;

  it('drops only the given profile and keeps unstamped shots', () => {
    const shots = [shotWith('aaa'), shotWith('bbb'), shotWith(undefined)];

    expect(excludeShotsByProfile(shots, 'aaa')).toEqual([shots[1], shots[2]]);
  });

  it('excludes nothing for a blank profile id', () => {
    const shots = [shotWith('aaa'), shotWith('bbb')];

    expect(excludeShotsByProfile(shots, '')).toEqual(shots);
  });
});

describe('computeDispersion', () => {
  const shotWith = (lateral: number | null | undefined, carry: number): Shot =>
    ({
      ball_speed_mph: 100,
      club: 'driver',
      estimated_carry_yards: carry,
      carry_spin_adjusted: null,
      lateral_yards: lateral,
    }) as Shot;

  it('returns an all-null result for an empty group', () => {
    const stats = computeDispersion([]);

    expect(stats).toEqual({
      shot_count: 0,
      total_shots: 0,
      mean_carry_yards: null,
      stdev_carry_yards: null,
      mean_lateral_yards: null,
      stdev_lateral_yards: null,
      left_share_pct: null,
      semi_major_yards: null,
      semi_minor_yards: null,
      ellipse_angle_deg: null,
    });
  });

  it('audits table-carry shots without failing: they count but do not contribute', () => {
    const stats = computeDispersion([shotWith(null, 200), shotWith(undefined, 210)]);

    expect(stats.total_shots).toBe(2);
    expect(stats.shot_count).toBe(0);
    expect(stats.mean_lateral_yards).toBeNull();
  });

  it('excludes shots whose carry is zero even with lateral data', () => {
    const stats = computeDispersion([shotWith(3, 0)]);

    expect(stats.total_shots).toBe(1);
    expect(stats.shot_count).toBe(0);
  });

  it('reports means with a single shot but no spread or ellipse', () => {
    const stats = computeDispersion([shotWith(4, 250)]);

    expect(stats.shot_count).toBe(1);
    expect(stats.mean_lateral_yards).toBe(4);
    expect(stats.mean_carry_yards).toBe(250);
    expect(stats.stdev_carry_yards).toBeNull();
    expect(stats.left_share_pct).toBe(0);
    expect(stats.semi_major_yards).toBeNull();
    expect(stats.ellipse_angle_deg).toBeNull();
  });

  it('shares the left-side percentage of contributing shots', () => {
    const stats = computeDispersion([shotWith(-3, 250), shotWith(1, 252), shotWith(-1, 248)]);

    expect(stats.left_share_pct).toBeCloseTo(200 / 3, 10);
  });

  it('prefers the spin-adjusted carry over the table estimate', () => {
    const shot = { ...shotWith(2, 200), carry_spin_adjusted: 250 } as Shot;

    expect(computeDispersion([shot, shot]).mean_carry_yards).toBe(250);
  });

  it('signs the bias right-positive and spreads with the sample estimator', () => {
    const stats = computeDispersion([shotWith(6, 250), shotWith(2, 250)]);

    expect(stats.mean_lateral_yards).toBeCloseTo(4, 10);
    expect(stats.stdev_lateral_yards).toBeCloseTo(Math.sqrt(8), 10);
  });

  it('orients the ellipse along the wider variance when uncorrelated', () => {
    // laterals [-2,-2,2,2] vs carries [100,110,110,100]: zero covariance,
    // carry spread dominates → vertical (90°) major axis.
    const stats = computeDispersion([
      shotWith(-2, 100),
      shotWith(-2, 110),
      shotWith(2, 110),
      shotWith(2, 100),
    ]);

    expect(stats.mean_lateral_yards).toBeCloseTo(0, 10);
    expect(stats.mean_carry_yards).toBeCloseTo(105, 10);
    expect(stats.semi_major_yards).toBeCloseTo(Math.sqrt(100 / 3), 10);
    expect(stats.semi_minor_yards).toBeCloseTo(Math.sqrt(16 / 3), 10);
    expect(stats.ellipse_angle_deg).toBeCloseTo(90, 10);
  });

  it('tilts the ellipse toward the correlated direction', () => {
    // laterals [0,1] vs carries [100,120]: perfect positive correlation →
    // major axis near the carry direction, slightly tilted by the lateral spread.
    const stats = computeDispersion([shotWith(0, 100), shotWith(1, 120)]);

    expect(stats.semi_major_yards).toBeCloseTo(Math.sqrt(200.5), 10);
    expect(stats.semi_minor_yards).toBeCloseTo(0, 10);
    expect(stats.ellipse_angle_deg).toBeCloseTo((Math.atan2(200, 10) * 180) / Math.PI, 10);
  });
});
