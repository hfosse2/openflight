interface TrendChartProps {
  /** Chronological values; an empty list renders nothing. */
  values: number[];
  ariaLabel: string;
}

const WIDTH = 220;
const HEIGHT = 56;
const PAD = 6;

/**
 * Dependency-free sparkline: mean reference line, value polyline, and an
 * emphasized dot on the most recent value. Flat and single-point series stay
 * finite (span-0 guard).
 */
export function TrendChart({ values, ariaLabel }: TrendChartProps) {
  if (values.length === 0) return null;

  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min;
  const mean = values.reduce((sum, v) => sum + v, 0) / values.length;
  const x = (index: number) =>
    values.length === 1 ? WIDTH / 2 : PAD + (index * (WIDTH - 2 * PAD)) / (values.length - 1);
  const y = (value: number) =>
    span === 0 ? HEIGHT / 2 : HEIGHT - PAD - ((value - min) * (HEIGHT - 2 * PAD)) / span;

  const polyline = values.map((v, i) => `${x(i).toFixed(2)},${y(v).toFixed(2)}`).join(' ');
  const lastY = y(values[values.length - 1]);

  return (
    <svg className="trend-chart" viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label={ariaLabel}>
      {span > 0 ? (
        <line
          className="trend-chart__mean"
          x1={PAD}
          x2={WIDTH - PAD}
          y1={y(mean).toFixed(2)}
          y2={y(mean).toFixed(2)}
        />
      ) : null}
      {values.length > 1 ? (
        <polyline className="trend-chart__line" points={polyline} fill="none" />
      ) : null}
      <circle
        className="trend-chart__last"
        cx={x(values.length - 1).toFixed(2)}
        cy={lastY.toFixed(2)}
        r={2.5}
      />
    </svg>
  );
}