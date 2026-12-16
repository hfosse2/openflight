import { create } from 'zustand';
import type { PowerStatus } from '../types/power';
import type { SimPlayer, SimShotInfo, SimStatus } from '../types/socket';

interface SystemState {
  connected: boolean;
  mockMode: boolean;
  debugMode: boolean;
  cloudUploadState: 'idle' | 'running' | 'complete' | 'error';
  cloudUploadMessage: string;
  simStatuses: Record<string, SimStatus>;
  latestSimShots: Record<string, SimShotInfo>;
  simPlayers: Record<string, SimPlayer>;
  serverClub: string | null;
  powerStatus: PowerStatus | null;
  setConnected: (connected: boolean) => void;
  setMockMode: (mockMode: boolean) => void;
  setDebugMode: (debugMode: boolean) => void;
  setCloudUploadStatus: (state: SystemState['cloudUploadState'], message: string) => void;
  setSimStatus: (status: SimStatus) => void;
  setLatestSimShot: (shot: SimShotInfo) => void;
  setSimPlayer: (player: SimPlayer) => void;
  setServerClub: (club: string | null) => void;
  setPowerStatus: (status: PowerStatus) => void;
}

export const useSystemStore = create<SystemState>((set) => ({
  connected: false,
  mockMode: false,
  debugMode: false,
  cloudUploadState: 'idle',
  cloudUploadMessage: '',
  simStatuses: {},
  latestSimShots: {},
  simPlayers: {},
  serverClub: null,
  powerStatus: null,
  setConnected: (connected) => set({ connected }),
  setMockMode: (mockMode) => set({ mockMode }),
  setDebugMode: (debugMode) => set({ debugMode }),
  setCloudUploadStatus: (cloudUploadState, cloudUploadMessage) => set({ cloudUploadState, cloudUploadMessage }),
  setSimStatus: (status) =>
    set((state) => ({
      simStatuses: { ...state.simStatuses, [status.target]: status },
    })),
  setLatestSimShot: (shot) =>
    set((state) => ({
      latestSimShots: { ...state.latestSimShots, [shot.target]: shot },
    })),
  setSimPlayer: (player) =>
    set((state) => ({
      simPlayers: { ...state.simPlayers, [player.target]: player },
    })),
  setServerClub: (serverClub) => set({ serverClub }),
  setPowerStatus: (status) => set({ powerStatus: status }),
}));

/**
 * Handedness the kiosk should display: LH if *any* connected sim reports a
 * left-handed player (the bay serves whoever swings next), else RH if every
 * report says so, else null (no sim has reported yet — stay silent rather
 * than guess).
 */
export function handednessFromSimPlayers(players: Record<string, SimPlayer>): 'LH' | 'RH' | null {
  const reported = Object.values(players).map((player) => player.handed);
  if (reported.includes('LH')) return 'LH';
  if (reported.includes('RH')) return 'RH';
  return null;
}
