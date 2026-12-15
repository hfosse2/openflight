import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Shot } from '../types/shot';
import type { ShotMessage, ShotUpdateMessage } from './handleShotMessage';

const ballShot = {
  mode: 'rolling-buffer',
  ball_speed_mph: 145,
  club: '7i',
  timestamp: '2026-08-23T12:00:00Z',
} as Shot;

class FakeAudioNode {
  connect() {
    return this;
  }
}

class FakeOscillator extends FakeAudioNode {
  type = 'sine';
  frequency = { setValueAtTime() {} };
  started = false;

  start() {
    this.started = true;
  }

  stop() {}
}

class FakeGain extends FakeAudioNode {
  gain = {
    setValueAtTime() {},
    exponentialRampToValueAtTime() {},
  };
}

class FakeAudioContext {
  state = 'running';
  currentTime = 0;
  destination = {};
  oscillators: FakeOscillator[] = [];

  resume() {
    return Promise.resolve();
  }

  createOscillator() {
    const oscillator = new FakeOscillator();
    this.oscillators.push(oscillator);
    return oscillator;
  }

  createGain() {
    return new FakeGain();
  }
}

describe('handleShotMessage', () => {
  afterEach(() => {
    vi.resetModules();
    vi.unstubAllGlobals();
  });

  it('plays a beep when a live ball shot is received', async () => {
    const context = new FakeAudioContext();
    vi.stubGlobal('window', {
      AudioContext: function AudioContext() {
        return context;
      },
    } as unknown as Window & typeof globalThis);

    const { handleShotMessage } = await import('./handleShotMessage');
    const { useShotStore } = await import('../stores/useShotStore');
    useShotStore.setState({
      latestShot: null,
      shots: [],
      isNewShot: false,
      shotProcessingPhase: null,
      shotVersion: 0,
    });

    handleShotMessage({
      shot: ballShot,
      stats: {
        shot_count: 1,
        avg_ball_speed: 145,
        max_ball_speed: 145,
        min_ball_speed: 145,
        avg_club_speed: null,
        avg_smash_factor: null,
        avg_carry_est: 0,
      },
    });

    expect(useShotStore.getState().latestShot).toEqual(ballShot);
    expect(context.oscillators.some((oscillator) => oscillator.started)).toBe(true);
  });

  it('updates late hardware metrics without replaying the shot cue', async () => {
    const context = new FakeAudioContext();
    vi.stubGlobal('window', {
      AudioContext: function AudioContext() {
        return context;
      },
    } as unknown as Window & typeof globalThis);

    const { handleShotUpdate } = await import('./handleShotMessage');
    const { useShotStore } = await import('../stores/useShotStore');
    useShotStore.setState({ latestShot: ballShot, shots: [ballShot], shotVersion: 1 });
    const enriched = { ...ballShot, launch_angle_vertical: 17.4 } as Shot;

    handleShotUpdate({
      shot: enriched,
      stats: {
        shot_count: 1,
        avg_ball_speed: 145,
        max_ball_speed: 145,
        min_ball_speed: 145,
        avg_club_speed: null,
        avg_smash_factor: null,
        avg_carry_est: 0,
      },
    });

    expect(useShotStore.getState().latestShot).toEqual(enriched);
    expect(context.oscillators.some((oscillator) => oscillator.started)).toBe(false);
  });

  it('keeps IWR dump feedback active after provisional OPS metrics arrive', async () => {
    vi.stubGlobal('window', {} as Window & typeof globalThis);

    const { handleShotMessage } = await import('./handleShotMessage');
    const { useShotStore } = await import('../stores/useShotStore');
    useShotStore.setState({
      latestShot: null,
      shots: [],
      shotProcessingPhase: 'calculating',
      shotProcessingShotTimestamp: null,
    });

    handleShotMessage({
      shot: ballShot,
      stats: {
        shot_count: 1,
        avg_ball_speed: 145,
        max_ball_speed: 145,
        min_ball_speed: 145,
        avg_club_speed: null,
        avg_smash_factor: null,
        avg_carry_est: 0,
      },
      pending: { iwr6843: true },
    });

    expect(useShotStore.getState().latestShot).toEqual(ballShot);
    expect(useShotStore.getState().shotProcessingPhase).toBe('iwr_dump');
    expect(useShotStore.getState().shotProcessingShotTimestamp).toBe(ballShot.timestamp);
  });

  it('keeps camera processing feedback active after provisional OPS metrics arrive', async () => {
    vi.stubGlobal('window', {} as Window & typeof globalThis);

    const { handleShotMessage } = await import('./handleShotMessage');
    const { useShotStore } = await import('../stores/useShotStore');

    handleShotMessage({
      shot: ballShot,
      stats: {
        shot_count: 1,
        avg_ball_speed: 145,
        max_ball_speed: 145,
        min_ball_speed: 145,
        avg_club_speed: null,
        avg_smash_factor: null,
        avg_carry_est: 0,
      },
      pending: { camera: true },
    });

    expect(useShotStore.getState().shotProcessingPhase).toBe('camera_processing');
    expect(useShotStore.getState().shotProcessingShotTimestamp).toBe(ballShot.timestamp);
  });

  it('clears hardware feedback immediately when enrichment is skipped', async () => {
    vi.stubGlobal('window', {} as Window & typeof globalThis);

    const { handleShotMessage, handleShotUpdate } = await import('./handleShotMessage');
    const { useShotStore } = await import('../stores/useShotStore');
    const stats = {
      shot_count: 1,
      avg_ball_speed: 145,
      max_ball_speed: 145,
      min_ball_speed: 145,
      avg_club_speed: null,
      avg_smash_factor: null,
      avg_carry_est: 0,
    };

    handleShotMessage({ shot: ballShot, stats, pending: { iwr6843: true } });
    handleShotUpdate({
      shot: ballShot,
      stats,
      pending: {},
      enrichment: {
        status: 'skipped',
        reason: 'queue_full',
        hardware: ['iwr6843'],
      },
    });

    const state = useShotStore.getState();
    expect(state.shotProcessingPhase).toBeNull();
    expect(state.shotProcessingShotTimestamp).toBeNull();
    expect(state.shots).toEqual([ballShot]);
  });
});

describe('handleShotMessage payload validation', () => {
  afterEach(() => {
    vi.resetModules();
    vi.unstubAllGlobals();
  });

  const malformedPayloads: [string, unknown][] = [
    ['undefined payload', undefined],
    ['null payload', null],
    ['empty payload', {}],
    ['shot without a timestamp', { shot: {} }],
    ['empty timestamp', { shot: { timestamp: '' } }],
    ['non-string timestamp', { shot: { timestamp: 42 } }],
  ];

  it.each(malformedPayloads)('ignores a malformed shot message (%s)', async (_label, payload) => {
    vi.stubGlobal('window', {} as Window & typeof globalThis);

    const { handleShotMessage } = await import('./handleShotMessage');
    const { useShotStore } = await import('../stores/useShotStore');
    useShotStore.setState({ latestShot: null, shots: [], shotProcessingPhase: null });

    // The socket server and the UI can run different versions; a malformed
    // payload must be dropped here, not crash panels during render.
    expect(() => handleShotMessage(payload as ShotMessage)).not.toThrow();
    const state = useShotStore.getState();
    expect(state.shots).toHaveLength(0);
    expect(state.latestShot).toBeNull();
    expect(state.shotProcessingPhase).toBeNull();
  });

  it('ignores a malformed shot update without touching the stored shot', async () => {
    vi.stubGlobal('window', {} as Window & typeof globalThis);

    const { handleShotUpdate } = await import('./handleShotMessage');
    const { useShotStore } = await import('../stores/useShotStore');
    useShotStore.setState({ latestShot: ballShot, shots: [ballShot], shotVersion: 1 });

    expect(() => handleShotUpdate({} as ShotUpdateMessage)).not.toThrow();
    expect(useShotStore.getState().shots).toEqual([ballShot]);
  });

  it('scores the shot against an active drill', async () => {
    vi.stubGlobal('window', {} as Window & typeof globalThis);

    const { handleShotMessage } = await import('./handleShotMessage');
    const { useShotStore } = await import('../stores/useShotStore');
    const { useDrillStore } = await import('../stores/useDrillStore');
    useShotStore.setState({ latestShot: null, shots: [], shotProcessingPhase: null });
    useDrillStore.setState({
      drill: { club: '7-iron', targetShots: 3, carryMinYd: 140, carryMaxYd: 155 },
      results: [],
    });

    handleShotMessage({
      shot: {
        mode: 'rolling-buffer',
        ball_speed_mph: 95,
        club: '7-iron',
        estimated_carry_yards: 148,
        timestamp: '2026-08-23T12:00:00Z',
      } as Shot,
      stats: {
        shot_count: 1,
        avg_ball_speed: 95,
        max_ball_speed: 95,
        min_ball_speed: 95,
        avg_club_speed: null,
        avg_smash_factor: null,
        avg_carry_est: 0,
      },
    });

    const { results } = useDrillStore.getState();
    expect(results).toHaveLength(1);
    expect(results[0].hit).toBe(true);
    expect(results[0].carryYd).toBe(148);
  });
});
