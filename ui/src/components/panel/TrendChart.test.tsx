import { renderToString } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { TrendChart } from './TrendChart';

const render = (values: number[]) =>
  renderToString(<TrendChart values={values} ariaLabel="Ball speed trend" />);

describe('TrendChart', () => {
  it('renders nothing for an empty series', () => {
    expect(render([])).toBe('');
  });

  it('draws the mean line, polyline, and last-point dot', () => {
    const html = render([10, 12, 11, 14]);

    expect(html).toContain('trend-chart__mean');
    expect(html).toContain('trend-chart__line');
    expect(html).toContain('trend-chart__last');
    const points = html.match(/points="([^"]+)"/)?.[1] ?? '';
    expect(points.trim().split(' ')).toHaveLength(4);
  });

  it('stays finite for a flat series and skips the mean line', () => {
    const html = render([7, 7, 7]);

    expect(html).not.toContain('NaN');
    expect(html).not.toContain('trend-chart__mean');
    expect(html).toContain('trend-chart__line');
  });

  it('renders a single value as one centered dot', () => {
    const html = render([9]);

    expect(html).not.toContain('polyline');
    expect(html).not.toContain('trend-chart__mean');
    expect(html).toContain('trend-chart__last');
    expect(html).not.toContain('NaN');
  });

  it('exposes the aria label', () => {
    expect(render([1, 2])).toContain('aria-label="Ball speed trend"');
  });
});