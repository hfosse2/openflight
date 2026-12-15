import { lazy, Suspense } from 'react';
import { useI18n } from '../i18n/useI18n';

// Lazy so the Three.js bundle only loads when the 3D view is opened; the
// kiosk's main path never pays for it.
const Flight3D = lazy(() => import('./Flight3D'));

interface Flight3DOverlayProps {
  /** The latest shot's `trajectory_3d`; null/empty renders nothing. */
  trace: Array<[number, number, number]> | null | undefined;
  onClose: () => void;
}

/**
 * Full-screen 3D ball-flight viewer (Phase 5), opened from the Live panel
 * header. Mirrors the drill setup overlay chrome.
 */
export function Flight3DOverlay({ trace, onClose }: Flight3DOverlayProps) {
  const { t } = useI18n();

  if (!trace || trace.length === 0) return null;

  return (
    <div className="flight3d-overlay" role="dialog" aria-modal="true" aria-label={t('flight3d.title')}>
      <div className="flight3d-overlay__header">
        <span className="flight3d-overlay__title">{t('flight3d.title')}</span>
        <button type="button" className="flight3d-overlay__close" onClick={onClose} aria-label={t('flight3d.close')}>
          ✕
        </button>
      </div>
      <div className="flight3d-overlay__body">
        <Suspense fallback={<div className="flight3d-overlay__loading" role="status">{t('flight3d.loading')}</div>}>
          <Flight3D trace={trace} />
        </Suspense>
      </div>
    </div>
  );
}