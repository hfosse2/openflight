import { renderToString } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { ShotTrace } from './ShotTrace';

const cyOf = (html: string): number =>
  Number(html.match(/class="shot-trace__end"[^>]*?cy="([\d.]+)"/)?.[1]);

describe('ShotTrace', () => {
  it('renders nothing for an empty trace', () => {
    expect(renderToString(<ShotTrace trace={[]} />)).toBe('');
  });

  it('draws the target line, path, and start/end markers', () => {
    const trace: Array<[number, number]> = [
      [0, 0],
      [90, 1.2],
      [180, 3.4],
      [270, 4.8],
    ];
    const html = renderToString(<ShotTrace trace={trace} />);

    expect(html).toContain('shot-trace__target');
    expect(html).toContain('shot-trace__path');
    expect(html).toContain('shot-trace__start');
    expect(html).toContain('shot-trace__end');
    const points = html.match(/points="([^"]+)"/)?.[1] ?? '';
    expect(points.trim().split(' ')).toHaveLength(4);
  });

  it('maps right-side curvature below the target line', () => {
    const straight = renderToString(<ShotTrace trace={[[0, 0], [250, 0]]} />);
    const fade = renderToString(<ShotTrace trace={[[0, 0], [125, 2], [250, 6]]} />);

    // Straight ends on the midline (H/2 = 48); a fade lands below it.
    expect(cyOf(straight)).toBeCloseTo(48, 5);
    expect(cyOf(fade)).toBeGreaterThan(cyOf(straight));
  });

  it('stays finite for a degenerate single-point trace', () => {
    const html = renderToString(<ShotTrace trace={[[0, 0]]} />);

    expect(html).not.toContain('NaN');
    expect(html).toContain('shot-trace__end');
  });

  it('exposes the localized aria label', () => {
    const html = renderToString(<ShotTrace trace={[[0, 0], [10, 0]]} />);

    expect(html).toContain('aria-label="Shot shape"');
  });
});