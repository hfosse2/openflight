import { renderToString } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Shot } from './types/shot';

const { shotState, profileState } = vi.hoisted(() => ({
  shotState: {
    latestShot: null,
    shots: [],
    isNewShot: false,
    shotProcessingPhase: null,
    shotVersion: 0,
  },
  profileState: {
    profiles: [],
    activeProfileId: '',
    loaded: false,
  },
}));

// zustand v5 renders getInitialState() during SSR (React's getServerSnapshot),
// so setState before renderToString never reaches components in this repo's
// test culture. The two stores whose contents drive /display scoping are
// mocked here with mutable state instead; every other store keeps its real
// (default) state.
vi.mock('./stores/useShotStore', () => ({
  useShotStore: Object.assign(
    (selector?: (state: typeof shotState) => unknown) => (selector ? selector(shotState) : shotState),
    {
      getState: () => shotState,
      setState: () => {},
      subscribe: () => () => {},
    }
  ),
}));

vi.mock('./stores/useProfileStore', () => ({
  useProfileStore: Object.assign(
    (selector?: (state: typeof profileState) => unknown) =>
      selector ? selector(profileState) : profileState,
    {
      getState: () => profileState,
      setState: () => {},
      subscribe: () => () => {},
    }
  ),
}));

import App from './App';

function makeShot(timestamp: string, profileId: string, ballSpeed: number): Shot {
  return {
    ball_speed_mph: ballSpeed,
    club_speed_mph: 100,
    smash_factor: 1.5,
    estimated_carry_yards: 250,
    carry_range: [240, 260],
    club: 'driver',
    timestamp,
    profile_id: profileId,
    peak_magnitude: 42,
    launch_angle_vertical: 13.4,
    launch_angle_horizontal: -1.2,
    launch_angle_confidence: 0.82,
    angle_source: 'radar',
    club_angle_deg: 1.1,
    club_path_deg: 2.5,
    spin_axis_deg: -3.1,
    spin_rpm: 2450,
    spin_confidence: 0.8,
    spin_quality: 'high',
    spin_source: 'calculated',
    carry_spin_adjusted: 261,
  };
}

function setStores(shots: Shot[], activeProfileId: string) {
  shotState.shots = shots;
  shotState.latestShot = shots[shots.length - 1] ?? null;
  shotState.isNewShot = false;
  shotState.shotProcessingPhase = null;
  shotState.shotVersion = shots.length;
  profileState.profiles = [
    { id: 'p1', name: 'Ana', created_at: '', settings: {} },
    { id: 'p2', name: 'Bo', created_at: '', settings: {} },
  ];
  profileState.activeProfileId = activeProfileId;
  profileState.loaded = true;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('App /display route profile scoping', () => {
  it('shows only the active profile\u2019s shots on the bay display', () => {
    vi.stubGlobal('window', {
      location: { pathname: '/display' },
      localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
    });
    setStores(
      [
        makeShot('2026-05-18T12:00:00Z', 'p1', 111.5),
        makeShot('2026-05-18T12:01:00Z', 'p2', 222.5),
      ],
      'p2'
    );

    const html = renderToString(<App />);

    // The active profile's shot is on the display...
    expect(html).toContain('222.5');
    // ...and another golfer's session must never leak onto the TV view,
    // just because the bay display is a different route.
    expect(html).not.toContain('111.5');
  });

  it('shows no shots at all while no profile is active', () => {
    vi.stubGlobal('window', {
      location: { pathname: '/display' },
      localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
    });
    setStores([makeShot('2026-05-18T12:00:00Z', 'p1', 111.5)], '');

    const html = renderToString(<App />);

    // Without an active profile there is no scoping to render: the display
    // stays on its ready state rather than guessing whose session to show.
    expect(html).toContain('Ready');
    expect(html).not.toContain('111.5');
  });
});