import { renderToString } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import type { DispersionPoint, DispersionStats } from '../../types/shot';
import { DispersionPlot } from './DispersionPlot';

const stats = (overrides: Partial<DispersionStats> = {}): DispersionStats => ({
  shot_count: 4,
  total_shots: 4,
  mean_carry_yards: 200,
  stdev_carry_yards: 5,
  mean_lateral_yards: 2,
  stdev_lateral_yards: 3,
  left_share_pct: 50,
  semi_major_yards: 6,
  semi_minor_yards: 2,
  ellipse_angle_deg: 90,
  ...overrides,
});

const points: DispersionPoint[] = [
  { lateral: -1, carry: 195 },
  { lateral: 3, carry: 205 },
  { lateral: 1, carry: 200 },
  { lateral: 5, carry: 198 },
];

const render = (plotPoints: DispersionPoint[], plotStats: DispersionStats) =>
  renderToString(<DispersionPlot points={plotPoints} stats={plotStats} />);

describe('DispersionPlot', () => {
  it('renders one circle per shot plus the target line', () => {
    const html = render(points, stats());

    expect(html).toContain('<svg');
    expect(html.match(/dispersion-plot__point/g)).toHaveLength(4);
    expect(html).toContain('dispersion-plot__target');
  });

  it('draws the covariance ellipse as a unit circle under a matrix transform', () => {
    const html = render(points, stats());

    expect(html).toContain('dispersion-plot__ellipse');
    expect(html).toMatch(/transform="matrix\(-?[\d.]+( -?[\d.]+){5}\)"/);
    expect(html).toContain('rx="1"');
  });

  it('keeps the ellipse outline at screen scale under the semi-axis matrix', () => {
    const html = render(points, stats());

    // The matrix scales the unit circle by tens of pixels; a scaling
    // stroke turns the 1.5-unit outline into a solid dome at kiosk size.
    expect(html).toContain('vector-effect="non-scaling-stroke"');
  });

  it('omits the ellipse when the stats lack one', () => {
    const html = render(
      [{ lateral: 2, carry: 250 }],
      stats({
        shot_count: 1,
        semi_major_yards: null,
        semi_minor_yards: null,
        ellipse_angle_deg: null,
      })
    );

    expect(html).not.toContain('dispersion-plot__ellipse');
    expect(html).toContain('dispersion-plot__point');
  });

  it('renders nothing for an empty point list', () => {
    expect(render([], stats({ shot_count: 0, total_shots: 0 }))).toBe('');
  });

  it('keeps a degenerate cloud inside a readable frame without NaN', () => {
    const html = render(
      [{ lateral: 0, carry: 200 }],
      stats({
        shot_count: 1,
        stdev_carry_yards: null,
        stdev_lateral_yards: null,
        semi_major_yards: null,
        semi_minor_yards: null,
        ellipse_angle_deg: null,
      })
    );

    expect(html).not.toContain('NaN');
    expect(html).toContain('dispersion-plot__target');
  });

  it('stays finite for a perfectly correlated group (zero minor axis)', () => {
    const html = render(
      [
        { lateral: 0, carry: 100 },
        { lateral: 1, carry: 120 },
      ],
      stats({
        shot_count: 2,
        total_shots: 2,
        mean_carry_yards: 110,
        mean_lateral_yards: 0.5,
        stdev_carry_yards: 14.14,
        stdev_lateral_yards: 0.71,
        semi_major_yards: 14.16,
        semi_minor_yards: 0,
        ellipse_angle_deg: 87.14,
      })
    );

    expect(html).not.toContain('NaN');
    expect(html).toContain('dispersion-plot__ellipse');
  });
});