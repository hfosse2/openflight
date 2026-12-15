import type { DispersionPoint, DispersionStats } from '../../types/shot';
import { useI18n } from '../../i18n/useI18n';

interface DispersionPlotProps {
  points: DispersionPoint[];
  stats: DispersionStats;
}

const WIDTH = 240;
const HEIGHT = 160;
const PAD = 14;
/** Minimum frame spans in yards, so identical shots still render readably. */
const MIN_X_SPAN = 8;
const MIN_Y_SPAN = 20;

function fitSpan(min: number, max: number, minSpan: number): [number, number] {
  if (max - min >= minSpan) return [min, max];
  const center = (min + max) / 2;
  return [center - minSpan / 2, center + minSpan / 2];
}

/**
 * Lateral-vs-carry scatter with the 1-sigma covariance ellipse, drawn in an
 * SVG viewBox so the kiosk scales it. The ellipse is a unit circle under a
 * matrix transform whose columns are the semi-axis vectors in screen space —
 * exact under the (non-uniform) x/y yard scales.
 */
export function DispersionPlot({ points, stats }: DispersionPlotProps) {
  const { t } = useI18n();
  if (points.length === 0) return null;

  const laterals = points.map((p) => p.lateral);
  const carries = points.map((p) => p.carry);
  // The target line (lateral = 0) always stays in frame.
  let xMin = Math.min(0, ...laterals);
  let xMax = Math.max(0, ...laterals);
  let yMin = Math.min(...carries);
  let yMax = Math.max(...carries);

  // Keep the ellipse in frame: its axis-aligned bounding box can exceed the
  // point cloud, since a 1-sigma semi-axis is not the data extreme.
  const hasEllipse =
    stats.semi_major_yards !== null &&
    stats.ellipse_angle_deg !== null &&
    stats.mean_lateral_yards !== null &&
    stats.mean_carry_yards !== null;
  if (hasEllipse) {
    const theta = ((stats.ellipse_angle_deg as number) * Math.PI) / 180;
    const a = stats.semi_major_yards as number;
    const b = stats.semi_minor_yards ?? 0;
    const extentX = Math.hypot(a * Math.cos(theta), b * Math.sin(theta));
    const extentY = Math.hypot(a * Math.sin(theta), b * Math.cos(theta));
    const meanLateral = stats.mean_lateral_yards as number;
    const meanCarry = stats.mean_carry_yards as number;
    xMin = Math.min(xMin, meanLateral - extentX);
    xMax = Math.max(xMax, meanLateral + extentX);
    yMin = Math.min(yMin, meanCarry - extentY);
    yMax = Math.max(yMax, meanCarry + extentY);
  }

  const [x0, x1] = fitSpan(xMin, xMax, MIN_X_SPAN);
  const [y0, y1] = fitSpan(yMin, yMax, MIN_Y_SPAN);
  // Margin so strokes and edge points are not clipped.
  const marginX = (x1 - x0) * 0.06;
  const marginY = (y1 - y0) * 0.06;
  const xLo = x0 - marginX;
  const xHi = x1 + marginX;
  const yLo = y0 - marginY;
  const yHi = y1 + marginY;

  const scaleX = (WIDTH - 2 * PAD) / (xHi - xLo);
  const scaleY = (HEIGHT - 2 * PAD) / (yHi - yLo);
  const px = (lateral: number) => PAD + (lateral - xLo) * scaleX;
  const py = (carry: number) => HEIGHT - PAD - (carry - yLo) * scaleY;

  let ellipseTransform: string | null = null;
  if (hasEllipse) {
    const theta = ((stats.ellipse_angle_deg as number) * Math.PI) / 180;
    const cos = Math.cos(theta);
    const sin = Math.sin(theta);
    const a = stats.semi_major_yards as number;
    const b = stats.semi_minor_yards ?? 0;
    // Data-space axis vectors -> screen-space columns of the matrix:
    // major = (cos, sin), minor = (-sin, cos); screen y grows downward.
    ellipseTransform = [
      (a * cos * scaleX).toFixed(2),
      (-a * sin * scaleY).toFixed(2),
      (-b * sin * scaleX).toFixed(2),
      (-b * cos * scaleY).toFixed(2),
      px(stats.mean_lateral_yards as number).toFixed(2),
      py(stats.mean_carry_yards as number).toFixed(2),
    ].join(' ');
  }

  return (
    <svg
      className="dispersion-plot"
      viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
      role="img"
      aria-label={t('stats.dispersionPlot')}
    >
      <line
        className="dispersion-plot__target"
        x1={px(0).toFixed(2)}
        y1={PAD}
        x2={px(0).toFixed(2)}
        y2={HEIGHT - PAD}
      />
      {ellipseTransform !== null ? (
        <ellipse
          className="dispersion-plot__ellipse"
          rx={1}
          ry={1}
          /* The unit circle is scaled by ~60x under the semi-axis matrix,
             which would scale the 1.5-unit stroke into a solid dome at
             kiosk size; non-scaling-stroke keeps the outline on-screen. */
          vectorEffect="non-scaling-stroke"
          transform={`matrix(${ellipseTransform})`}
        />
      ) : null}
      {points.map((point, index) => (
        <circle
          key={index}
          className="dispersion-plot__point"
          cx={px(point.lateral).toFixed(2)}
          cy={py(point.carry).toFixed(2)}
          r={3}
        />
      ))}
    </svg>
  );
}