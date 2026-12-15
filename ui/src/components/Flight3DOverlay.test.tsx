import { renderToString } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { Flight3DOverlay } from './Flight3DOverlay';

const trace: Array<[number, number, number]> = [
  [0, 0, 0],
  [120, 2, 40],
  [250, 5, 0],
];

describe('Flight3DOverlay', () => {
  it('renders nothing without a 3D trace', () => {
    expect(renderToString(<Flight3DOverlay trace={null} onClose={() => {}} />)).toBe('');
    expect(renderToString(<Flight3DOverlay trace={[]} onClose={() => {}} />)).toBe('');
  });

  it('shows the dialog chrome and a loading state while the scene chunk loads', () => {
    const html = renderToString(<Flight3DOverlay trace={trace} onClose={() => {}} />);

    expect(html).toContain('role="dialog"');
    expect(html).toContain('aria-modal="true"');
    expect(html).toContain('3D ball flight');
    expect(html).toContain('Close 3D flight');
    // The lazy scene suspends during SSR: the fallback stands in.
    expect(html).toContain('Loading 3D view');
    expect(html).not.toContain('<canvas');
  });
});