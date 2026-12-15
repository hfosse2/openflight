import { renderToString } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import type { Shot } from '../../types/shot';
import type { WhatIfReport } from '../../services/whatif';
import { AnalysisPanel, WhatIfTable } from './AnalysisPanel';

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
    shot_number: 1,
    ...overrides,
  } as Shot;
}

const render = (shots: Shot[]) => renderToString(<AnalysisPanel shots={shots} profileName="James" />);

describe('AnalysisPanel', () => {
  it('shows empty states for a fresh session', () => {
    const html = render([]);
    expect(html).toContain('Session insights');
    expect(html).toContain('No shots yet');
    expect(html).toContain('No shots with launch angle and spin yet');
  });

  it('lists coach insights and the what-if controls when shots exist', () => {
    const shots = Array.from({ length: 8 }, (_, index) =>
      makeShot({
        shot_number: index + 1,
        timestamp: `2026-12-15T10:${String(index).padStart(2, '0')}:00Z`,
        carry_spin_adjusted: 250 + index,
      })
    );
    const html = render(shots);
    expect(html).toContain('Shots: 8');
    expect(html).toContain('Carry trend');
    // What-if controls: base shot select, sweep chips, run button.
    expect(html).toContain('Base shot');
    expect(html).toContain('#1 · driver');
    expect(html).toContain('Run what-if');
    expect(html).toContain('panel-chip--active'); // spin selected by default
  });

  it('hides the what-if sandbox when no shot has launch conditions', () => {
    const shots = [
      makeShot({ launch_angle_vertical: null, spin_rpm: null, shot_number: 1 }),
      makeShot({ launch_angle_vertical: null, spin_rpm: null, shot_number: 2, timestamp: '2026-12-15T10:01:00Z' }),
    ];
    const html = render(shots);
    expect(html).toContain('No shots with launch angle and spin yet');
    expect(html).not.toContain('Run what-if');
  });
});

describe('WhatIfTable', () => {
  const report: WhatIfReport = {
    base: {
      ball_speed_mph: 150,
      launch_angle_v: 12,
      launch_angle_h: 0,
      spin_rpm: 2500,
      spin_axis_deg: 0,
    },
    air_density: 1.225,
    baseline: {
      carry_yd: 244.6,
      apex_yd: 27.2,
      lateral_yd: 0,
      total_yd: 269.3,
      flight_s: 6.12,
      landing_speed_mph: 64.3,
      landing_angle_deg: 34.3,
    },
    sweeps: {
      spin: {
        unit: 'rpm',
        label: 'Spin',
        results: [-500, -250, 0, 250, 500].map((offset, index) => ({
          offset,
          carry_yd: 244.6 + index - 2,
          apex_yd: 27.2,
          lateral_yd: 0,
          total_yd: 269.3,
          flight_s: 6.12,
          landing_speed_mph: 64.3,
          landing_angle_deg: 34.3,
        })),
      },
    },
  };

  it('renders the baseline row plus one row per offset', () => {
    // Strip SSR text-node comment separators so plain substring checks work.
    const html = renderToString(<WhatIfTable report={report} sweepParam="spin" />).replace(/<!-- -->/g, '');
    expect(html).toContain('Baseline');
    expect(html).toContain('245'); // baseline carry, rounded
    expect(html).toContain('-500 rpm');
    expect(html).toContain('+500 rpm');
    expect(html).toContain('Δ');
  });

  it('renders nothing when the sweep parameter is absent', () => {
    expect(renderToString(<WhatIfTable report={report} sweepParam="launch" />)).toBe('');
  });
});
