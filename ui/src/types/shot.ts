export type SpinQuality = 'high' | 'medium' | 'low' | 'experimental' | 'withheld';

export interface CameraReplay {
  id: string;
  frame_count: number;
  trigger_frame: number;
  playback_fps: number;
  duration_seconds: number;
  display_mirror_horizontal: boolean;
}

export interface Shot {
  mode?: 'rolling-buffer' | 'mock' | 'swing-speed';
  shot_number?: number | null;
  ball_speed_mph: number;
  club_speed_mph: number | null;
  smash_factor: number | null;
  estimated_carry_yards: number;
  carry_range: [number, number];
  club: string;
  profile_id?: string;
  profile_name?: string;
  timestamp: string;
  impact_timestamp?: number | null;
  peak_magnitude: number | null;
  // Launch angle data (from K-LD7 radar (deprecated), camera, or estimation)
  launch_angle_vertical: number | null;
  launch_angle_horizontal: number | null;
  launch_angle_confidence: number | null;
  launch_angle_vertical_confidence?: number | null;
  launch_angle_horizontal_confidence?: number | null;
  launch_angle_vertical_source?: string | null;
  launch_angle_horizontal_source?: string | null;
  angle_source: 'radar' | 'camera' | 'estimated' | null;
  club_angle_deg: number | null;
  club_path_deg: number | null;
  experimental_attack_angle_deg?: number | null;
  experimental_attack_angle_status?: string | null;
  experimental_club_path_deg?: number | null;
  experimental_club_path_status?: string | null;
  experimental_fused_attack_angle_deg?: number | null;
  experimental_fused_club_path_deg?: number | null;
  experimental_fused_status?: string | null;
  experimental_fused_attack_angle_confidence?: 'high' | 'medium' | 'low' | 'withheld' | null;
  experimental_fused_club_path_confidence?: 'high' | 'medium' | 'low' | 'withheld' | null;
  experimental_fused_clubhead_speed_ratio?: number | null;
  experimental_camera_trace_deg?: number | null;
  experimental_aoa_offset_source?: string | null;
  iwr6843_horizontal_deg?: number | null;
  iwr6843_horizontal_confidence?: number | null;
  experimental_camera_horizontal_deg?: number | null;
  experimental_camera_horizontal_confidence?: number | null;
  experimental_camera_horizontal_status?: string | null;
  experimental_camera_iwr_delta_deg?: number | null;
  experimental_camera_iwr_crosscheck?: string | null;
  experimental_camera_spin_axis_status?: string | null;
  experimental_camera_spin_axis_direction?: 'left' | 'right' | null;
  experimental_camera_spin_axis_curvature?: number | null;
  experimental_camera_spin_axis_confidence?: string | null;
  spin_axis_deg: number | null;
  // Rolling buffer mode spin data
  spin_rpm: number | null;
  spin_confidence: number | null;
  spin_quality: SpinQuality | null;
  spin_source: 'measured' | 'calculated' | null;
  spin_method?: string | null;
  spin_multipath_fade_hz?: number | null;
  carry_spin_adjusted: number | null;
  // Ballistic trajectory outcomes (server physics simulator; null when the
  // table estimator handled the shot).
  apex_yards?: number | null;
  landing_speed_mph?: number | null;
  landing_angle_deg?: number | null;
  total_yards?: number | null;
  // Signed landing lateral offset from the physics simulator (yards, right
  // positive). Null when the simulator did not run (table carry).
  lateral_yards?: number | null;
  // Top-down flight trace [[downrange_yd, lateral_yd], ...] from the
  // simulator, downsampled to <= 40 points. Null with table carry.
  trajectory_trace?: Array<[number, number]> | null;
  // Full 3D flight path [[x_yd, y_yd, z_yd], ...] from the same simulator
  // run, downsampled to <= 80 points. Null with table carry.
  trajectory_3d?: Array<[number, number, number]> | null;
  swing_speed_duration_ms?: number;
  swing_speed_reading_count?: number;
  swing_speed_trigger_mph?: number;
  training_implement?: string;
  training_implement_label?: string;
  camera_replay?: CameraReplay | null;
}

export interface SessionStats {
  shot_count: number;
  avg_ball_speed: number;
  max_ball_speed: number;
  min_ball_speed: number;
  std_dev?: number;
  avg_club_speed: number | null;
  avg_smash_factor: number | null;
  avg_carry_est: number;
  // Rolling buffer mode spin stats
  avg_spin_rpm?: number | null;
  spin_detection_rate?: number;
  mode?: 'rolling-buffer';
}

export interface SessionState {
  stats: SessionStats;
  shots: Shot[];
  club?: string;
}

export interface TriggerDiagnostic {
  timestamp: string;
  trigger_type: string;
  accepted: boolean;
  reason: string;
  response_bytes: number;
  total_readings: number;
  outbound_readings: number;
  inbound_readings: number;
  peak_outbound_mph: number;
  peak_inbound_mph: number;
  all_outbound_speeds: number[];
  all_inbound_speeds: number[];
  peak_outbound_magnitude: number;
  peak_inbound_magnitude: number;
  latency_ms: number | null;
  // Present when accepted (shot created):
  ball_speed_mph?: number | null;
  club_speed_mph?: number | null;
  spin_rpm?: number | null;
  carry_yards?: number | null;
  iwr6843?: IWR6843Diagnostic;
}

export type IWR6843DiagnosticState = 'accepted' | 'rejected' | 'error';

export interface IWR6843Diagnostic {
  state: IWR6843DiagnosticState;
  reason: string;
  angle_deg?: number;
}

export interface TriggerDiagnosticUpdate {
  timestamp: string;
  iwr6843: IWR6843Diagnostic;
}

export interface TriggerStatus {
  mode: 'rolling-buffer' | 'mock' | 'swing-speed';
  trigger_type: string | null;
  radar_connected: boolean;
  radar_port: string | null;
  triggers_total: number;
  triggers_accepted: number;
  triggers_rejected: number;
}

export interface SwingSpeedStats {
  count: number;
  last_speed_mph: number;
  best_speed_mph: number;
  avg_speed_mph: number;
}

export interface SwingSpeedStatsFilter {
  profileId?: string | null;
  trainingImplement?: string | null;
  club?: string | null;
}

export function isSwingSpeedShot(shot: Shot | null): boolean {
  return shot?.mode === 'swing-speed' || shot?.club === 'Swing Speed';
}

export function getSwingSpeedMph(shot: Shot): number {
  return shot.club_speed_mph ?? shot.ball_speed_mph;
}

export function filterShotsByProfile(shots: Shot[], profileId: string): Shot[] {
  if (!profileId) return [];
  return shots.filter((shot) => shot.profile_id === profileId);
}

export function excludeShotsByProfile(shots: Shot[], profileId: string): Shot[] {
  if (!profileId) return shots;
  return shots.filter((shot) => shot.profile_id !== profileId);
}

function normalizeToken(value: string | null | undefined): string {
  return (value?.trim() || '').toLowerCase();
}

export function filterSwingSpeedShots(shots: Shot[], filter: SwingSpeedStatsFilter = {}): Shot[] {
  const scoped = filter.profileId ? filterShotsByProfile(shots, filter.profileId) : shots;
  const trainingImplement = normalizeToken(filter.trainingImplement);
  const club = normalizeToken(filter.club);

  return scoped.filter((shot) => {
    if (!isSwingSpeedShot(shot)) {
      return false;
    }

    if (trainingImplement) {
      const shotImplement = normalizeToken(shot.training_implement);
      const shotImplementLabel = normalizeToken(shot.training_implement_label);
      const shotClub = normalizeToken(shot.club);

      return (
        shotImplement === trainingImplement ||
        shotImplementLabel === trainingImplement ||
        shotClub === trainingImplement
      );
    }

    if (club && normalizeToken(shot.club) !== club) {
      return false;
    }

    return true;
  });
}

export function computeSwingSpeedStats(shots: Shot[], filter: SwingSpeedStatsFilter = {}): SwingSpeedStats {
  const swingSpeeds = filterSwingSpeedShots(shots, filter).map(getSwingSpeedMph);

  if (swingSpeeds.length === 0) {
    return {
      count: 0,
      last_speed_mph: 0,
      best_speed_mph: 0,
      avg_speed_mph: 0,
    };
  }

  const total = swingSpeeds.reduce((sum, speed) => sum + speed, 0);

  return {
    count: swingSpeeds.length,
    last_speed_mph: swingSpeeds[swingSpeeds.length - 1],
    best_speed_mph: Math.max(...swingSpeeds),
    avg_speed_mph: total / swingSpeeds.length,
  };
}

/**
 * Compute session stats from an array of shots.
 */
export function computeStats(shots: Shot[]): SessionStats {
  if (shots.length === 0) {
    return {
      shot_count: 0,
      avg_ball_speed: 0,
      max_ball_speed: 0,
      min_ball_speed: 0,
      avg_club_speed: null,
      avg_smash_factor: null,
      avg_carry_est: 0,
    };
  }

  const ballSpeeds = shots.map((s) => s.ball_speed_mph);
  const clubSpeeds = shots.map((s) => s.club_speed_mph).filter((v): v is number => v !== null);
  const smashFactors = shots.map((s) => s.smash_factor).filter((v): v is number => v !== null);
  const carries = shots.map((s) => s.estimated_carry_yards);

  const mean = (arr: number[]) => arr.reduce((a, b) => a + b, 0) / arr.length;
  const stdDev = (arr: number[]) => {
    if (arr.length < 2) return 0;
    const m = mean(arr);
    return Math.sqrt(arr.reduce((sum, x) => sum + (x - m) ** 2, 0) / (arr.length - 1));
  };

  return {
    shot_count: shots.length,
    avg_ball_speed: mean(ballSpeeds),
    max_ball_speed: Math.max(...ballSpeeds),
    min_ball_speed: Math.min(...ballSpeeds),
    std_dev: stdDev(ballSpeeds),
    avg_club_speed: clubSpeeds.length > 0 ? mean(clubSpeeds) : null,
    avg_smash_factor: smashFactors.length > 0 ? mean(smashFactors) : null,
    avg_carry_est: mean(carries),
  };
}

/**
 * Get unique clubs from shots array.
 */
export function getUniqueClubs(shots: Shot[]): string[] {
  const clubs = new Set(shots.map((s) => s.club));
  return Array.from(clubs);
}

export interface DispersionStats {
  /** Shots with both a carry and a simulator lateral offset. */
  shot_count: number;
  /** Every shot in the group, including ones without lateral data. */
  total_shots: number;
  mean_carry_yards: number | null;
  stdev_carry_yards: number | null;
  /** Signed bias in yards; positive = right of the mean line. */
  mean_lateral_yards: number | null;
  stdev_lateral_yards: number | null;
  /** Share of contributing shots that landed left of the target line, 0-100. */
  left_share_pct: number | null;
  /** 1-sigma covariance-ellipse semi-axes, in yards (needs >= 2 shots). */
  semi_major_yards: number | null;
  semi_minor_yards: number | null;
  /**
   * Major-axis orientation in degrees, measured counter-clockwise from the
   * +lateral (right) axis in the lateral/carry plot plane.
   */
  ellipse_angle_deg: number | null;
}

export interface DispersionPoint {
  lateral: number;
  carry: number;
}

const EMPTY_DISPERSION: DispersionStats = {
  shot_count: 0,
  total_shots: 0,
  mean_carry_yards: null,
  stdev_carry_yards: null,
  mean_lateral_yards: null,
  stdev_lateral_yards: null,
  left_share_pct: null,
  semi_major_yards: null,
  semi_minor_yards: null,
  ellipse_angle_deg: null,
};

/**
 * Extract (lateral, carry) pairs for the shots that contribute to dispersion:
 * those with a simulator lateral offset and a positive carry. Table-carry
 * shots are dropped here but counted by computeDispersion's total_shots,
 * mirroring the quality-gated camera metrics (audited, never failed).
 */
export function dispersionPoints(shots: Shot[]): DispersionPoint[] {
  const carryOf = (shot: Shot): number => shot.carry_spin_adjusted ?? shot.estimated_carry_yards;
  return shots
    .filter(
      (shot) => shot.lateral_yards !== null && shot.lateral_yards !== undefined && carryOf(shot) > 0
    )
    .map((shot) => ({ lateral: shot.lateral_yards as number, carry: carryOf(shot) }));
}

/**
 * Dispersion of a shot group (typically one club): carry spread, lateral
 * bias, and the 1-sigma covariance ellipse in (lateral, carry) space.
 */
export function computeDispersion(shots: Shot[]): DispersionStats {
  const points = dispersionPoints(shots);
  const n = points.length;
  if (n === 0) {
    return { ...EMPTY_DISPERSION, total_shots: shots.length };
  }

  const laterals = points.map((p) => p.lateral);
  const carries = points.map((p) => p.carry);
  const mean = (arr: number[]) => arr.reduce((sum, x) => sum + x, 0) / arr.length;
  const meanLateral = mean(laterals);
  const meanCarry = mean(carries);
  const sampleVariance = (arr: number[], meanValue: number) =>
    arr.reduce((sum, x) => sum + (x - meanValue) ** 2, 0) / (n - 1);

  let stdevLateral: number | null = null;
  let stdevCarry: number | null = null;
  let semiMajor: number | null = null;
  let semiMinor: number | null = null;
  let angleDeg: number | null = null;

  if (n >= 2) {
    const varLateral = sampleVariance(laterals, meanLateral);
    const varCarry = sampleVariance(carries, meanCarry);
    const covLateralCarry =
      points.reduce((sum, p) => sum + (p.lateral - meanLateral) * (p.carry - meanCarry), 0) /
      (n - 1);
    stdevLateral = Math.sqrt(varLateral);
    stdevCarry = Math.sqrt(varCarry);

    // Covariance ellipse: eigendecomposition of [[var_l, cov_lc], [cov_lc, var_c]].
    const trace = varLateral + varCarry;
    const det = varLateral * varCarry - covLateralCarry ** 2;
    const disc = Math.sqrt(Math.max(0, trace * trace - 4 * det));
    const lambdaMax = (trace + disc) / 2;
    const lambdaMin = Math.max(0, (trace - disc) / 2);
    semiMajor = Math.sqrt(lambdaMax);
    semiMinor = Math.sqrt(lambdaMin);

    // Major eigenvector direction: (cov_lc, lambdaMax - var_l) when there is
    // correlation, otherwise the axis with the larger variance.
    if (Math.abs(covLateralCarry) > 1e-12) {
      angleDeg = (Math.atan2(lambdaMax - varLateral, covLateralCarry) * 180) / Math.PI;
    } else {
      angleDeg = varLateral >= varCarry ? 0 : 90;
    }
  }

  return {
    shot_count: n,
    total_shots: shots.length,
    mean_carry_yards: meanCarry,
    stdev_carry_yards: stdevCarry,
    mean_lateral_yards: meanLateral,
    stdev_lateral_yards: stdevLateral,
    left_share_pct: (100 * laterals.filter((lateral) => lateral < 0).length) / n,
    semi_major_yards: semiMajor,
    semi_minor_yards: semiMinor,
    ellipse_angle_deg: angleDeg,
  };
}
