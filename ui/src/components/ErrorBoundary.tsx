import { Component, type ErrorInfo, type ReactNode } from 'react';
import { useI18n } from '../i18n/useI18n';
import './ErrorBoundary.css';

const AUTO_RELOAD_DELAY_MS = 10_000;
const MAX_AUTO_RELOADS = 3;
const RELOAD_COUNT_KEY = 'openflight.errorBoundary.autoReloads';

interface ErrorBoundaryState {
  error: Error | null;
  autoReloadScheduled: boolean;
}

interface ErrorFallbackProps {
  error: Error | null;
  autoReloadScheduled: boolean;
  onReload: () => void;
}

export function ErrorFallback({ error, autoReloadScheduled, onReload }: ErrorFallbackProps) {
  const { t } = useI18n();
  return (
    <div className="error-boundary" role="alert">
      <h1>{t('error.title')}</h1>
      <p>{autoReloadScheduled ? t('error.reloading') : t('error.body')}</p>
      {error ? <pre className="error-boundary__detail">{error.message}</pre> : null}
      <button type="button" onClick={onReload}>
        {t('error.reload')}
      </button>
    </div>
  );
}

/**
 * Last line of defence for the kiosk: a render crash would otherwise leave a
 * blank screen nobody is around to notice. On crash it shows an actionable
 * fallback and reloads automatically — at most MAX_AUTO_RELOADS times per
 * session, so a deterministic crash (corrupt persisted state, bad build)
 * cannot turn the kiosk into an endless reload loop.
 */
export class ErrorBoundary extends Component<{ children: ReactNode }, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null, autoReloadScheduled: false };

  private reloadTimer: ReturnType<typeof setTimeout> | null = null;

  static getDerivedStateFromError(error: Error): Partial<ErrorBoundaryState> {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('OpenFlight UI crashed:', error, info.componentStack);
    this.scheduleAutoReload();
  }

  componentWillUnmount() {
    if (this.reloadTimer !== null) clearTimeout(this.reloadTimer);
  }

  private scheduleAutoReload() {
    // SSR and test environments: no window means no timers and no storage.
    if (typeof window === 'undefined') return;

    let reloads = 0;
    try {
      reloads = Number(window.sessionStorage.getItem(RELOAD_COUNT_KEY)) || 0;
    } catch {
      // Storage unusable (privacy mode etc.): skip auto-reload rather than
      // risk an unbounded loop we cannot count.
      return;
    }
    if (reloads >= MAX_AUTO_RELOADS) return;

    try {
      window.sessionStorage.setItem(RELOAD_COUNT_KEY, String(reloads + 1));
    } catch {
      // Worst case we over-reload past the cap; still better than a dead kiosk.
    }
    this.setState({ autoReloadScheduled: true });
    this.reloadTimer = setTimeout(() => window.location.reload(), AUTO_RELOAD_DELAY_MS);
  }

  private reloadNow = () => {
    window.location.reload();
  };

  render() {
    if (this.state.error !== null) {
      return (
        <ErrorFallback
          error={this.state.error}
          autoReloadScheduled={this.state.autoReloadScheduled}
          onReload={this.reloadNow}
        />
      );
    }
    return this.props.children;
  }
}
