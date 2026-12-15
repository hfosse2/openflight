import { renderToString } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { ErrorBoundary, ErrorFallback } from './ErrorBoundary';

const noop = () => {};

describe('ErrorBoundary', () => {
  it('renders children when nothing crashes', () => {
    const html = renderToString(
      <ErrorBoundary>
        <div className="healthy" />
      </ErrorBoundary>
    );

    expect(html).toContain('healthy');
    expect(html).not.toContain('error-boundary');
  });

  it('maps a caught error onto fallback state', () => {
    const error = new Error('boom-test');

    expect(ErrorBoundary.getDerivedStateFromError(error)).toEqual({ error });
  });

  it('shows an actionable fallback when the interface crashes', () => {
    // Legacy SSR re-throws instead of rendering boundary fallbacks, so the
    // fallback contract is tested directly; the client wiring in main.tsx is
    // React's own, well-tested boundary semantics.
    const html = renderToString(
      <ErrorFallback error={new Error('boom-test')} autoReloadScheduled={false} onReload={noop} />
    );

    expect(html).toContain('error-boundary');
    expect(html).toContain('role="alert"');
    expect(html).toContain('OpenFlight hit a problem');
    // The kiosk must never show a blank screen: a reload control is mandatory.
    expect(html).toContain('Reload now');
    // The error message is shown for diagnosis.
    expect(html).toContain('boom-test');
  });

  it('tells the user when an automatic reload is already scheduled', () => {
    const html = renderToString(
      <ErrorFallback error={null} autoReloadScheduled onReload={noop} />
    );

    expect(html).toContain('Reloading automatically');
    // No error object means no detail block.
    expect(html).not.toContain('error-boundary__detail');
  });
});
