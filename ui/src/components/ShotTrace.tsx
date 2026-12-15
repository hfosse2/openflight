import { useI18n } from '../i18n/useI18n';

interface ShotTraceProps {
  /** [[downrange_yd, lateral_yd], ...] from the server physics simulator. */
  trace: Array<[number, number]>;
}

const WIDTH = 320;
const HEIGHT = 96;
const PAD = 8;
/** Minimum frame spans in yards, so straight/short shots stay readable. */
const MIN_X_SPAN = 50;
const MIN_Y_SPAN = 5;

/**
 * Top-down shot-shape trace for the TV display (C4 / Phase 5): downrange
 * flows left→right, lateral is symmetric around the target line, and the
 * lateral axis auto-scales so a few yards of fade are visible across a
 * 250-yard flight — the same exaggeration commercial shot tracers use.
 * Right-handed side (target right) curves toward the bottom of the frame,
 * matching a bird's-eye map with the tee on the left.
 */
export function ShotTrace({ trace }: ShotTraceProps) {
  const { t } = useI18n();
  if (trace.length === 0) return null;

  const last = trace[trace.length - 1];
  const maxX = Math.max(last[0], MIN_X_SPAN);
  const maxLateral = Math.max(...trace.map(([, lateral]) => Math.abs(lateral)), MIN_Y_SPAN);

  const scaleX = (WIDTH - 2 * PAD) / maxX;
  const scaleY = (HEIGHT - 2 * PAD) / (2 * maxLateral);
  const px = (downrange: number) => PAD + downrange * scaleX;
  const py = (lateral: number) => HEIGHT / 2 + lateral * scaleY;

  const path = trace.map(([x, lateral]) => `${px(x).toFixed(1)},${py(lateral).toFixed(1)}`).join(' ');

  return (
    <svg className="shot-trace" viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label={t('display.shotTrace')}>
      <line
        className="shot-trace__target"
        x1={PAD}
        y1={HEIGHT / 2}
        x2={WIDTH - PAD}
        y2={HEIGHT / 2}
      />
      <polyline className="shot-trace__path" points={path} fill="none" />
      <circle
        className="shot-trace__start"
        cx={px(trace[0][0]).toFixed(1)}
        cy={py(trace[0][1]).toFixed(1)}
        r={2.5}
      />
      <circle
        className="shot-trace__end"
        cx={px(last[0]).toFixed(1)}
        cy={py(last[1]).toFixed(1)}
        r={3.5}
      />
    </svg>
  );
}