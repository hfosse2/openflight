import { create } from 'zustand';
import { isSwingSpeedShot, type Shot } from '../types/shot';

export interface DrillDefinition {
  /** Club id matching `Shot.club` (the ClubType wire value, e.g. '7-iron'). */
  club: string;
  targetShots: number;
  carryMinYd: number;
  carryMaxYd: number;
}

export interface DrillResult {
  timestamp: string;
  carryYd: number;
  hit: boolean;
}

/** Wire shape of the completion summary pushed to the server log. */
export interface DrillCompletePayload {
  club: string;
  targetShots: number;
  carryMinYd: number;
  carryMaxYd: number;
  hits: number;
  results: Array<{ timestamp: string; carryYd: number; hit: boolean }>;
}

interface DrillState {
  drill: DrillDefinition | null;
  results: DrillResult[];
  /** True once the completion summary has been pushed to the server. */
  recorded: boolean;
  startDrill: (drill: DrillDefinition) => void;
  cancelDrill: () => void;
  recordShot: (shot: Shot) => void;
  markRecorded: () => void;
}

/**
 * Kiosk-side drill mode (Phase 5): a club-specific target-carry window the
 * session is scored against, shot by shot. The drill lives on the kiosk, not
 * the server — evaluation reads the same carry convention the panels use
 * (`carry_spin_adjusted ?? estimated_carry_yards`). Shots for other clubs
 * and swing-speed swings are ignored, not counted as misses.
 */
export const useDrillStore = create<DrillState>((set, get) => ({
  drill: null,
  results: [],
  recorded: false,

  startDrill: (drill) => set({ drill, results: [], recorded: false }),

  cancelDrill: () => set({ drill: null, results: [], recorded: false }),

  recordShot: (shot) => {
    const { drill, results } = get();
    if (!drill || results.length >= drill.targetShots) return;
    if (shot.club !== drill.club) return;
    if (isSwingSpeedShot(shot)) return;
    const carryYd = shot.carry_spin_adjusted ?? shot.estimated_carry_yards;
    // A shot with no carry estimate cannot be scored; ignore it rather than
    // record a phantom miss (and a NaN average).
    if (typeof carryYd !== 'number' || !Number.isFinite(carryYd)) return;
    set({
      results: [
        ...results,
        {
          timestamp: shot.timestamp,
          carryYd,
          hit: carryYd >= drill.carryMinYd && carryYd <= drill.carryMaxYd,
        },
      ],
    });
  },

  markRecorded: () => set({ recorded: true }),
}));