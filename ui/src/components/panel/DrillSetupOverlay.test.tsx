import { renderToString } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { DrillSetupOverlay } from './DrillSetupOverlay';

describe('DrillSetupOverlay', () => {
  it('renders the dialog with title and start/cancel actions', () => {
    const html = renderToString(<DrillSetupOverlay onClose={() => {}} />);

    expect(html).toContain('role="dialog"');
    expect(html).toContain('aria-modal="true"');
    expect(html).toContain('Drill setup');
    expect(html).toContain('Start drill');
    expect(html).toContain('Cancel');
  });

  it('shows the default target and carry window with the unit', () => {
    const html = renderToString(<DrillSetupOverlay onClose={() => {}} />);

    expect(html).toContain('Target shots');
    expect(html).toContain('Carry window');
    // Defaults: the plan's example drill — 10 shots, 140-155 yd window.
    expect(html).toContain('>10<');
    expect(html).toContain('>140<');
    expect(html).toContain('>155<');
    expect(html).toContain('yds');
  });

  it('marks the default club (7-iron) as pressed', () => {
    const html = renderToString(<DrillSetupOverlay onClose={() => {}} />);

    expect(html).toContain('7 Iron');
    // Exactly one club tile carries aria-pressed=true.
    expect((html.match(/aria-pressed="true"/g) ?? [])?.length).toBe(1);
    expect(html).toContain('aria-pressed="false"');
    expect(html).toContain('Driver');
  });
});