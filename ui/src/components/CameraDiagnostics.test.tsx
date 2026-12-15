import { renderToString } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import type { RadarConfig } from '../types/socket';
import type { Shot, TriggerStatus } from '../types/shot';
import { CameraDiagnostics } from './CameraDiagnostics';
import { DebugPanel } from './DebugPanel';

function makeShot(overrides: Partial<Shot> = {}): Shot {
  return {
    ball_speed_mph: 150,
    club_speed_mph: 100,
    smash_factor: 1.5,
    estimated_carry_yards: 250,
    carry_range: [240, 260],
    club: 'driver',
    timestamp: '2026-05-18T12:00:00Z',
    peak_magnitude: null,
    launch_angle_vertical: null,
    launch_angle_horizontal: null,
    launch_angle_confidence: null,
    angle_source: null,
    club_angle_deg: null,
    club_path_deg: null,
    spin_axis_deg: null,
    spin_rpm: null,
    spin_confidence: null,
    spin_quality: null,
    spin_source: null,
    carry_spin_adjusted: null,
    ...overrides,
  };
}

const radarConfig: RadarConfig = {
  min_speed: 0,
  max_speed: 50,
  min_magnitude: 500,
  transmit_power: 3,
};

const triggerStatus: TriggerStatus = {
  mode: 'rolling-buffer',
  trigger_type: 'sound',
  radar_connected: true,
  radar_port: null,
  triggers_total: 1,
  triggers_accepted: 1,
  triggers_rejected: 0,
};

describe('CameraDiagnostics', () => {
  it('shows the empty state before any shot exists', () => {
    const html = renderToString(<CameraDiagnostics shot={null} />);

    expect(html).toContain('Camera diagnostics');
    expect(html).toContain('No shot yet');
  });

  it('says so when a shot carries no camera data at all', () => {
    const html = renderToString(<CameraDiagnostics shot={makeShot()} />);

    expect(html).toContain('No camera data for this shot');
  });

  it('explains an accepted chained club-delivery estimate', () => {
    const html = renderToString(
      <CameraDiagnostics
        shot={makeShot({
          experimental_fused_status: 'chained_high',
          experimental_fused_attack_angle_deg: -1.8,
          experimental_fused_club_path_deg: 0.7,
          experimental_fused_attack_angle_confidence: 'high',
          experimental_fused_club_path_confidence: 'high',
        })}
      />
    );

    expect(html).toContain('Club delivery');
    expect(html).toContain('Camera value used');
    // The raw status code stays visible for engineers...
    expect(html).toContain('chained_high');
    // ...next to a localized explanation and the numbers.
    expect(html).toContain('Chained camera+IWR estimate, high confidence.');
    expect(html).toContain('-1.8°');
    expect(html).toContain('0.7°');
    expect(html).toContain('Attack confidence');
  });

  it('classifies a composite withheld status by its decision segment', () => {
    const html = renderToString(
      <CameraDiagnostics
        shot={makeShot({
          experimental_camera_horizontal_status:
            'camera_withheld_fallback_iwr:withheld_jackknife_instability',
          experimental_camera_iwr_delta_deg: 1.2,
        })}
      />
    );

    expect(html).toContain('Horizontal launch');
    expect(html).toContain('Radar value used');
    // The full composite code is shown verbatim, not truncated or guessed.
    expect(html).toContain('camera_withheld_fallback_iwr:withheld_jackknife_instability');
    expect(html).toContain('The camera track was too weak; the radar value was used.');
    expect(html).toContain('1.2°');
  });

  it('explains a declined clubhead track', () => {
    const html = renderToString(
      <CameraDiagnostics
        shot={makeShot({ experimental_fused_status: 'rejected_no_stable_clubhead' })}
      />
    );

    expect(html).toContain('Camera declined');
    expect(html).toContain('rejected_no_stable_clubhead');
    expect(html).toContain('No stable clubhead track through impact.');
  });

  it('flags a fusion error distinctly', () => {
    const html = renderToString(
      <CameraDiagnostics shot={makeShot({ experimental_fused_status: 'error' })} />
    );

    expect(html).toContain('Fusion error');
    expect(html).toContain('The fusion raised an exception; see the session log.');
  });

  it('shows unknown decline codes verbatim instead of guessing', () => {
    const html = renderToString(
      <CameraDiagnostics shot={makeShot({ experimental_fused_status: 'rejected_brand_new' })} />
    );

    expect(html).toContain('Camera declined');
    expect(html).toContain('rejected_brand_new');
  });

  it('renders the sensor cross-check even when no status codes exist', () => {
    const html = renderToString(
      <CameraDiagnostics
        shot={makeShot({ experimental_camera_iwr_crosscheck: 'camera_without_iwr_range' })}
      />
    );

    expect(html).toContain('Sensor cross-check');
    expect(html).toContain('audit the radar or its calibration');
  });

  it('shows unknown cross-check codes verbatim', () => {
    const html = renderToString(
      <CameraDiagnostics
        shot={makeShot({ experimental_camera_iwr_crosscheck: 'brand_new_check' })}
      />
    );

    expect(html).toContain('brand_new_check');
  });

  it('shows the clubhead/OPS speed ratio with the delivery numbers', () => {
    const html = renderToString(
      <CameraDiagnostics
        shot={makeShot({
          experimental_fused_status: 'chained_high',
          experimental_fused_clubhead_speed_ratio: 1.03,
        })}
      />
    );

    expect(html).toContain('Clubhead/OPS speed');
    expect(html).toContain('1.03');
  });

  it('shows the spin-axis proxy with bend direction and curvature', () => {
    const html = renderToString(
      <CameraDiagnostics
        shot={makeShot({
          experimental_camera_spin_axis_status: 'accepted_experimental',
          experimental_camera_spin_axis_direction: 'right',
          experimental_camera_spin_axis_curvature: 187.3,
          experimental_camera_spin_axis_confidence: 'experimental',
        })}
      />
    );

    expect(html).toContain('Spin-axis proxy');
    expect(html).toContain('Right');
    expect(html).toContain('187.3');
    expect(html).toContain('directional proxy only');
  });

  it('classifies the accepted spin-axis proxy as a camera value', () => {
    const html = renderToString(
      <CameraDiagnostics
        shot={makeShot({
          experimental_camera_spin_axis_status: 'accepted_experimental',
          experimental_camera_spin_axis_direction: 'left',
        })}
      />
    );

    expect(html).toContain('Camera value used');
    expect(html).toContain('Left');
  });

  it('renders the spin-axis row when it is the only camera signal', () => {
    const html = renderToString(
      <CameraDiagnostics
        shot={makeShot({
          experimental_camera_spin_axis_status: 'withheld_curvature_not_significant',
        })}
      />
    );

    expect(html).toContain('Spin-axis proxy');
    expect(html).toContain('path looked straight');
  });

  it('shows unknown spin-axis codes verbatim', () => {
    const html = renderToString(
      <CameraDiagnostics
        shot={makeShot({ experimental_camera_spin_axis_status: 'withheld_brand_new_gate' })}
      />
    );

    expect(html).toContain('withheld_brand_new_gate');
  });

  it('renders inside the DebugPanel status tab', () => {
    const html = renderToString(
      <DebugPanel
        enabled={false}
        readings={[]}
        shotLogs={[]}
        radarConfig={radarConfig}
        mockMode={false}
        onToggle={() => {}}
        onUpdateConfig={() => {}}
        onReinitializeRadar={async () => ({ ok: true, message: '' })}
        triggerDiagnostics={[]}
        triggerStatus={triggerStatus}
        shot={makeShot({ experimental_fused_status: 'chained_experimental' })}
      />
    );

    expect(html).toContain('Camera diagnostics');
    expect(html).toContain('chained_experimental');
  });
});