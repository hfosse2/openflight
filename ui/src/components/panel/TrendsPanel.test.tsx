import { renderToString } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import type { Shot } from '../../types/shot';
import { TrendsPanel } from './TrendsPanel';

function makeShot(overrides: Partial<Shot> = {}): Shot {
  return {
    ball_speed_mph: 100,
    club_speed_mph: 70,
    smash_factor: 1.43,
    estimated_carry_yards: 200,
    carry_range: [195, 205],
    club: 'driver',
    profile_id: 'james',
    profile_name: 'James',
    timestamp: '2026-08-19T10:00:00Z',
    peak_magnitude: 100,
    launch_angle_vertical: 13,
    launch_angle_horizontal: 0,
    launch_angle_confidence: 0.8,
    angle_source: 'radar',
    club_angle_deg: null,
    club_path_deg: null,
    spin_axis_deg: null,
    spin_rpm: 2600,
    spin_confidence: 0.9,
    spin_quality: 'high',
    spin_source: 'measured',
    spin_method: null,
    carry_spin_adjusted: null,
    ...overrides,
  } as Shot;
}

const render = (shots: Shot[], profileId = 'james') =>
  renderToString(
    <TrendsPanel shots={shots} profileId={profileId} profileName="James" />
  ).replace(/<!-- -->/g, '');

describe('TrendsPanel', () => {
  it('shows the empty state before any shots', () => {
    const html = render([]);

    expect(html).toContain('No shots yet');
    expect(html).not.toContain('trends-panel__club');
  });

  it('ignores shots from other profiles', () => {
    const html = render([makeShot({ profile_id: 'alex', club: '7-iron' })]);

    expect(html).toContain('No shots yet');
    expect(html).not.toContain('7-IRON');
  });

  it('renders ball speed and smash rows per club', () => {
    const html = render([
      makeShot(),
      makeShot({ ball_speed_mph: 104, smash_factor: 1.48, timestamp: 'b' }),
      makeShot({ club: '7-iron', ball_speed_mph: 90, smash_factor: 1.34, timestamp: 'c' }),
    ]);

    expect(html).toContain('DRIVER');
    expect(html).toContain('7-IRON');
    expect(html).toContain('Ball speed');
    expect(html).toContain('Smash factor');
    expect(html).toContain('2 shots');
    expect(html).toContain('1 shot'); // singular for the 7-iron section
    // Four charts (2 clubs × 2 metrics), each with a last-value dot. Only the
    // driver's two-shot series draw a polyline; the 7-iron's single shot is a
    // dot-only chart.
    expect(html.match(/trend-chart__last/g)).toHaveLength(4);
    expect(html.match(/trend-chart__line/g)).toHaveLength(2);
  });

  it('skips the smash row when no shot has a smash factor', () => {
    const html = render([
      makeShot({ smash_factor: null }),
      makeShot({ smash_factor: null, timestamp: 'b' }),
    ]);

    expect(html).toContain('Ball speed');
    expect(html).not.toContain('Smash factor');
  });

  it('charts swing speed for swing-speed sessions', () => {
    const html = render([
      makeShot({ mode: 'swing-speed', club: 'Swing Speed', club_speed_mph: 72, smash_factor: null }),
      makeShot({
        mode: 'swing-speed',
        club: 'Swing Speed',
        club_speed_mph: 75,
        smash_factor: null,
        timestamp: 'b',
      }),
    ]);

    expect(html).toContain('Swing speed');
    expect(html).toContain('2 swings');
    expect(html).not.toContain('Ball speed');
    expect(html).not.toContain('Smash factor');
  });

  it('shows the newest value and the average in the readout', () => {
    const html = render([
      makeShot({ ball_speed_mph: 100 }),
      makeShot({ ball_speed_mph: 104, timestamp: 'b' }),
    ]);

    expect(html).toContain('104.0');
    expect(html).toContain('Avg 102.0');
  });
});