import { renderToString } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import Flight3D from './Flight3D';

const trace: Array<[number, number, number]> = [
  [0, 0, 0],
  [120, 2, 40],
  [250, 5, 0],
];

describe('Flight3D', () => {
  it('is server-renderable: the WebGL scene only starts in the browser', () => {
    // The scene is built inside useEffect, so SSR must produce just the
    // container — a throw here would break the lazy overlay's first paint.
    const html = renderToString(<Flight3D trace={trace} />);

    expect(html).toContain('flight3d__canvas');
    expect(html).toContain('role="img"');
    expect(html).toContain('Three-dimensional ball flight path');
  });
});