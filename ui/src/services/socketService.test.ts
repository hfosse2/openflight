import { beforeEach, describe, expect, it, vi } from 'vitest';

const { handlers } = vi.hoisted(() => ({
  handlers: new Map<string, (data?: unknown) => void>(),
}));

vi.mock('socket.io-client', () => ({
  io: vi.fn(() => ({
    on: (event: string, handler: (data?: unknown) => void) => {
      handlers.set(event, handler);
    },
    close: vi.fn(),
    emit: vi.fn(),
  })),
}));

import { socketService } from './socketService';
import { useShotStore } from '../stores/useShotStore';
import { useSystemStore } from '../stores/useSystemStore';
import type { Shot } from '../types/shot';

const fakeShot = { timestamp: 't1' } as Shot;

function connectWithHandlers() {
  socketService.connect();
}

beforeEach(() => {
  socketService.disconnect();
  handlers.clear();
  useSystemStore.setState({
    cloudUploadState: 'idle',
    cloudUploadMessage: '',
    connected: false,
    serverClub: null,
  });
  useShotStore.setState({
    shots: [],
    latestShot: null,
    shotProcessingPhase: null,
    shotProcessingShotTimestamp: null,
  });
});

describe('socketService disconnect recovery', () => {
  it('resets a stuck uploading state when the link drops', () => {
    // The completion event travels with the connection: a "running" upload
    // whose socket died can never report back, so the UI must not stay
    // stuck on "Uploading..." forever.
    useSystemStore.getState().setCloudUploadStatus('running', 'Uploading...');

    connectWithHandlers();
    handlers.get('disconnect')?.();

    expect(useSystemStore.getState().cloudUploadState).toBe('idle');
    expect(useSystemStore.getState().connected).toBe(false);
  });

  it('keeps terminal upload states so the user still sees the outcome', () => {
    useSystemStore.getState().setCloudUploadStatus('complete', 'Uploaded');

    connectWithHandlers();
    handlers.get('disconnect')?.();

    expect(useSystemStore.getState().cloudUploadState).toBe('complete');
  });

  it('finishes in-flight shot processing on disconnect', () => {
    connectWithHandlers();
    useShotStore.getState().startShotProcessing('calculating');

    handlers.get('disconnect')?.();

    expect(useShotStore.getState().shotProcessingPhase).toBeNull();
  });
});

describe('socketService session_state guard', () => {
  it('keeps existing shots when the payload has no shots array', () => {
    useShotStore.getState().setShots([fakeShot]);

    connectWithHandlers();
    handlers.get('session_state')?.({});

    expect(useShotStore.getState().shots).toEqual([fakeShot]);
  });

  it('replaces shots for a well-formed payload', () => {
    useShotStore.getState().setShots([fakeShot]);
    const replacement = { timestamp: 't2' } as Shot;

    connectWithHandlers();
    handlers.get('session_state')?.({ shots: [replacement] });

    expect(useShotStore.getState().shots).toEqual([replacement]);
  });
});
