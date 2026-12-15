import { useI18n, type MessageKey } from '../i18n/useI18n';
import type { Shot } from '../types/shot';
import './CameraDiagnostics.css';

/**
 * Camera quality-gate diagnostics for the latest shot.
 *
 * Every camera metric OpenFlight produces is experimental and quality-gated:
 * when it declines, the backend records a machine-readable status code on the
 * shot (`experimental_camera_horizontal_status`, `experimental_fused_status`).
 * This component makes those declines explainable — a badge for the outcome,
 * the raw code for engineers, and a localized reason for the common cases.
 * Unknown codes are shown verbatim rather than guessed at.
 */

type CameraState = 'experimental' | 'radar' | 'withheld' | 'error' | 'inactive';

const STATE_LABEL_KEYS: Record<CameraState, MessageKey> = {
  experimental: 'camera.diag.state.experimental',
  radar: 'camera.diag.state.radar',
  withheld: 'camera.diag.state.withheld',
  error: 'camera.diag.state.error',
  inactive: 'camera.diag.state.inactive',
};

/** Statuses where a camera value was actually selected. */
const CAMERA_SELECTED = new Set([
  'camera_assisted_high',
  'camera_assisted_experimental',
  'camera_assisted_experimental_agreement',
  'camera_experimental_disagreement',
  'camera_experimental_no_iwr',
  'camera_only_experimental',
  'accepted_experimental',
  'chained_high',
  'chained_experimental',
  'camera_ops_fallback',
  'approach_high',
  'approach_mixed',
  'approach_aoa_only',
  'approach_path_only',
  'fused',
  'ok',
]);

/** Statuses where the camera declined and the radar value stands. */
const RADAR_STANDS = new Set(['radar', 'camera_withheld_fallback_iwr']);

/** Sensor cross-check codes the fusion can record, with their explanations. */
const CROSSCHECK_KEYS: Record<string, MessageKey> = {
  iwr_depth_fused: 'camera.diag.crosscheck.iwr_depth_fused',
  camera_without_iwr_range: 'camera.diag.crosscheck.camera_without_iwr_range',
  camera_silent_iwr_stands: 'camera.diag.crosscheck.camera_silent_iwr_stands',
};

const WHY_KEYS: Record<string, MessageKey> = {
  camera_assisted_high: 'camera.diag.why.camera_assisted_high',
  camera_assisted_experimental: 'camera.diag.why.camera_assisted_experimental',
  camera_assisted_experimental_agreement: 'camera.diag.why.camera_assisted_experimental_agreement',
  camera_experimental_disagreement: 'camera.diag.why.camera_experimental_disagreement',
  camera_experimental_no_iwr: 'camera.diag.why.camera_experimental_no_iwr',
  camera_only_experimental: 'camera.diag.why.camera_only_experimental',
  radar: 'camera.diag.why.radar',
  camera_withheld_fallback_iwr: 'camera.diag.why.camera_withheld_fallback_iwr',
  camera_withheld_iwr_implausible: 'camera.diag.why.camera_withheld_iwr_implausible',
  rejected_no_camera_capture: 'camera.diag.why.rejected_no_camera_capture',
  rejected_missing_camera_frames: 'camera.diag.why.rejected_missing_camera_frames',
  rejected_no_iwr_runtime: 'camera.diag.why.rejected_no_iwr_runtime',
  rejected_missing_tee_geometry: 'camera.diag.why.rejected_missing_tee_geometry',
  rejected_unstable_consensus: 'camera.diag.why.rejected_unstable_consensus',
  rejected_no_stable_clubhead: 'camera.diag.why.rejected_no_stable_clubhead',
  rejected_no_ball: 'camera.diag.why.rejected_no_ball',
  rejected_no_impact: 'camera.diag.why.rejected_no_impact',
  rejected_invalid_timing: 'camera.diag.why.rejected_invalid_timing',
  rejected_low_light: 'camera.diag.why.rejected_low_light',
  rejected_lighting_quality: 'camera.diag.why.rejected_lighting_quality',
  overexposed: 'camera.diag.why.overexposed',
  rejected_insufficient_features: 'camera.diag.why.rejected_insufficient_features',
  rejected_no_ops_speed: 'camera.diag.why.rejected_no_ops_speed',
  rejected_speed_ratio: 'camera.diag.why.rejected_speed_ratio',
  rejected_velocity_dispersion: 'camera.diag.why.rejected_velocity_dispersion',
  insufficient_pairs: 'camera.diag.why.insufficient_pairs',
  camera_ops_fallback: 'camera.diag.why.camera_ops_fallback',
  chained_high: 'camera.diag.why.chained_high',
  chained_experimental: 'camera.diag.why.chained_experimental',
  accepted_experimental: 'camera.diag.why.accepted_experimental',
  withheld_insufficient_track: 'camera.diag.why.withheld_insufficient_track',
  withheld_short_window: 'camera.diag.why.withheld_short_window',
  withheld_fit_failed: 'camera.diag.why.withheld_fit_failed',
  withheld_high_residual: 'camera.diag.why.withheld_high_residual',
  withheld_curvature_not_significant: 'camera.diag.why.withheld_curvature_not_significant',
  withheld_reference_ball_not_found: 'camera.diag.why.withheld_reference_ball_not_found',
  withheld_reference_ball_out_of_bounds: 'camera.diag.why.withheld_reference_ball_out_of_bounds',
  rejected_invalid_camera_frames: 'camera.diag.why.rejected_invalid_camera_frames',
  rejected_invalid_camera_timing: 'camera.diag.why.rejected_invalid_camera_timing',
  rejected_no_post_trigger_frames: 'camera.diag.why.rejected_no_post_trigger_frames',
  error: 'camera.diag.why.error',
};

interface Classified {
  state: CameraState;
  code: string | null;
}

/**
 * The horizontal status can be a composite `decision:estimate` when the
 * estimator withheld; both refer to the same outcome, so classification keys
 * off the first segment while the raw string is still displayed verbatim.
 */
function classifyStatus(status: string | null | undefined): Classified {
  if (!status) return { state: 'inactive', code: null };
  if (status === 'error') return { state: 'error', code: status };
  const head = status.includes(':') ? status.split(':', 1)[0] : status;
  if (CAMERA_SELECTED.has(head)) return { state: 'experimental', code: status };
  if (RADAR_STANDS.has(head)) return { state: 'radar', code: status };
  return { state: 'withheld', code: status };
}

function formatDeg(value: number | null | undefined): string | null {
  return value == null ? null : `${value.toFixed(1)}°`;
}

interface StatusRowProps {
  title: string;
  status: string | null | undefined;
  details: [string, string][];
}

function StatusRow({ title, status, details }: StatusRowProps) {
  const { t } = useI18n();
  const { state, code } = classifyStatus(status);
  const head = code?.includes(':') ? code.split(':', 1)[0] : code;
  const whyKey = head ? WHY_KEYS[head] : undefined;

  return (
    <div className="camera-diag__row">
      <div className="camera-diag__row-header">
        <span className="camera-diag__title">{title}</span>
        <span className={`camera-diag__badge camera-diag__badge--${state}`}>
          {t(STATE_LABEL_KEYS[state])}
        </span>
      </div>
      {code ? <code className="camera-diag__code">{code}</code> : null}
      {whyKey ? <p className="camera-diag__why">{t(whyKey)}</p> : null}
      {details.length > 0 && (
        <dl className="camera-diag__details">
          {details.map(([label, value]) => (
            <div className="camera-diag__detail" key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  );
}

export function CameraDiagnostics({ shot }: { shot: Shot | null }) {
  const { t } = useI18n();

  if (!shot) {
    return (
      <div className="debug-panel__section">
        <h4>{t('camera.diag.title')}</h4>
        <p className="debug-panel__empty">{t('camera.diag.noShot')}</p>
      </div>
    );
  }

  const horizontal = shot.experimental_camera_horizontal_status ?? null;
  const delivery = shot.experimental_fused_status ?? null;
  const crosscheck = shot.experimental_camera_iwr_crosscheck ?? null;
  const spinAxis = shot.experimental_camera_spin_axis_status ?? null;
  const hasValues = [
    shot.experimental_camera_horizontal_deg,
    shot.experimental_camera_iwr_delta_deg,
    shot.experimental_fused_attack_angle_deg,
    shot.experimental_fused_club_path_deg,
    shot.experimental_fused_clubhead_speed_ratio,
    shot.experimental_camera_spin_axis_curvature,
  ].some((value) => value != null);

  if (!horizontal && !delivery && !crosscheck && !spinAxis && !hasValues) {
    return (
      <div className="debug-panel__section">
        <h4>{t('camera.diag.title')}</h4>
        <p className="debug-panel__empty">{t('camera.diag.noData')}</p>
      </div>
    );
  }

  const horizontalDetails: [string, string][] = [];
  const cameraDeg = formatDeg(shot.experimental_camera_horizontal_deg);
  if (cameraDeg) horizontalDetails.push([t('camera.diag.cameraDeg'), cameraDeg]);
  const delta = formatDeg(shot.experimental_camera_iwr_delta_deg);
  if (delta) horizontalDetails.push([t('camera.diag.delta'), delta]);

  const deliveryDetails: [string, string][] = [];
  const attackDeg = formatDeg(shot.experimental_fused_attack_angle_deg);
  if (attackDeg) deliveryDetails.push([t('camera.diag.attack'), attackDeg]);
  const pathDeg = formatDeg(shot.experimental_fused_club_path_deg);
  if (pathDeg) deliveryDetails.push([t('camera.diag.path'), pathDeg]);
  if (shot.experimental_fused_attack_angle_confidence) {
    deliveryDetails.push([t('camera.diag.attackTier'), shot.experimental_fused_attack_angle_confidence]);
  }
  if (shot.experimental_fused_club_path_confidence) {
    deliveryDetails.push([t('camera.diag.pathTier'), shot.experimental_fused_club_path_confidence]);
  }
  if (shot.experimental_fused_clubhead_speed_ratio != null) {
    deliveryDetails.push([
      t('camera.diag.clubheadRatio'),
      shot.experimental_fused_clubhead_speed_ratio.toFixed(2),
    ]);
  }

  const spinAxisDetails: [string, string][] = [];
  if (shot.experimental_camera_spin_axis_direction) {
    spinAxisDetails.push([
      t('camera.diag.spinAxisBend'),
      shot.experimental_camera_spin_axis_direction === 'right'
        ? t('camera.diag.spinAxisRight')
        : t('camera.diag.spinAxisLeft'),
    ]);
  }
  if (shot.experimental_camera_spin_axis_curvature != null) {
    spinAxisDetails.push([
      t('camera.diag.spinAxisCurvature'),
      shot.experimental_camera_spin_axis_curvature.toFixed(1),
    ]);
  }

  return (
    <div className="debug-panel__section">
      <h4>{t('camera.diag.title')}</h4>
      <p className="debug-panel__hint">{t('camera.diag.subtitle')}</p>
      <StatusRow title={t('camera.diag.horizontal')} status={horizontal} details={horizontalDetails} />
      <StatusRow title={t('camera.diag.delivery')} status={delivery} details={deliveryDetails} />
      <StatusRow title={t('camera.diag.spinAxis')} status={spinAxis} details={spinAxisDetails} />
      {crosscheck ? (
        <div className="camera-diag__row">
          <div className="camera-diag__row-header">
            <span className="camera-diag__title">{t('camera.diag.crosscheck')}</span>
          </div>
          <p className="camera-diag__why">
            {CROSSCHECK_KEYS[crosscheck] ? t(CROSSCHECK_KEYS[crosscheck]) : crosscheck}
          </p>
        </div>
      ) : null}
    </div>
  );
}