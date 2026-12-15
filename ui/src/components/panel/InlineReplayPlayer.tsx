import { useI18n } from '../../i18n/useI18n';
import type { CameraReplay } from '../../types/shot';
import type { CameraReplayDialogState } from '../CameraReplayDialog';

interface InlineReplayPlayerProps {
  replay: CameraReplay;
  state: CameraReplayDialogState;
  onRetry: () => void;
  onPlaybackError?: () => void;
}

/**
 * Camera replay embedded in a shot row (Phase 5): the compact sibling of
 * CameraReplayDialog for the Shots panel. Native video controls (the kiosk
 * browser provides scrub/playback-rate); the preparation and error states
 * share the dialog's state union so both players fail the same way.
 */
export function InlineReplayPlayer({ replay, state, onRetry, onPlaybackError }: InlineReplayPlayerProps) {
  const { t } = useI18n();

  if (state.kind === 'preparing') {
    return (
      <div className="inline-replay inline-replay--status" role="status">
        {t('replay.preparing')}
      </div>
    );
  }

  if (state.kind === 'error') {
    return (
      <div className="inline-replay inline-replay--error" role="alert">
        <span>{state.stage === 'playback' ? t('replay.playbackError') : t('replay.error')}</span>
        <button type="button" className="inline-replay__retry" onClick={onRetry}>
          {t('replay.tryAgain')}
        </button>
      </div>
    );
  }

  return (
    <div className="inline-replay">
      <video
        src={state.videoUrl}
        className={`inline-replay__video ${replay.display_mirror_horizontal ? 'inline-replay__video--mirrored' : ''}`}
        aria-label={t('replay.video')}
        controls
        autoPlay
        muted
        playsInline
        onError={onPlaybackError}
      />
    </div>
  );
}