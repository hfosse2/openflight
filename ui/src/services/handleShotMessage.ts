import type { SessionStats, Shot } from '../types/shot';
import { useShotStore } from '../stores/useShotStore';
import { useDrillStore } from '../stores/useDrillStore';
import { playSwingCapturedCue } from '../utils/audioCue';

export interface ShotMessage {
  shot: Shot;
  stats: SessionStats;
  pending?: {
    iwr6843?: boolean;
    camera?: boolean;
  };
}

export interface ShotUpdateMessage {
  shot: Shot;
  stats: SessionStats;
  pending?: Record<string, boolean>;
  enrichment?: {
    status: 'skipped';
    reason: string;
    hardware: string[];
  };
}

/**
 * Minimal runtime guard for wire payloads. The socket server and the UI can
 * be on different versions; a malformed `shot` that reaches the store would
 * crash panels during render (a blank kiosk) instead of being ignored here.
 * `timestamp` is the identity of every shot in the store, so it is the one
 * field whose absence makes the payload unusable.
 */
function isPlausibleShot(value: unknown): value is Shot {
  return (
    typeof value === 'object' &&
    value !== null &&
    typeof (value as Shot).timestamp === 'string' &&
    (value as Shot).timestamp.length > 0
  );
}

export function handleShotMessage(data: ShotMessage) {
  const shot = data?.shot;
  if (!isPlausibleShot(shot)) {
    console.warn('Ignoring malformed shot message');
    return;
  }
  const shotStore = useShotStore.getState();
  shotStore.addShot(shot);
  useDrillStore.getState().recordShot(shot);
  if (data.pending?.iwr6843 && data.pending?.camera) {
    shotStore.startShotProcessing('hardware_enrichment', shot.timestamp);
  } else if (data.pending?.iwr6843) {
    shotStore.startShotProcessing('iwr_dump', shot.timestamp);
  } else if (data.pending?.camera) {
    shotStore.startShotProcessing('camera_processing', shot.timestamp);
  }
  playSwingCapturedCue();
}

export function handleShotUpdate(data: ShotUpdateMessage) {
  const shot = data?.shot;
  if (!isPlausibleShot(shot)) {
    console.warn('Ignoring malformed shot_update message');
    return;
  }
  useShotStore.getState().updateShot(shot);
}
