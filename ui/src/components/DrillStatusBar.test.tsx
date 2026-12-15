import { renderToString } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import type { DrillDefinition, DrillResult } from '../stores/useDrillStore';

const { drillState } = vi.hoisted(() => ({
  drillState: {
    drill: null as DrillDefinition | null,
    results: [] as DrillResult[],
    recorded: false,
    startDrill: () => {},
    cancelDrill: () => {},
    recordShot: () => {},
    markRecorded: () => {},
  },
}));

// zustand v5 renders getInitialState() during SSR (React's getServerSnapshot),
// so setState before renderToString never reaches the component in this
// repo's test culture. Mock the store with mutable state instead; the real
// store logic is covered by useDrillStore.test.ts.
vi.mock('../stores/useDrillStore', () => ({
  useDrillStore: Object.assign(
    (selector?: (state: typeof drillState) => unknown) => (selector ? selector(drillState) : drillState),
    {
      getState: () => drillState,
      setState: () => {},
      subscribe: () => () => {},
    }
  ),
}));

import { drillCompletePayload, drillSummary } from '../utils/drill';
import { DrillStatusBar } from './DrillStatusBar';

const drill = { club: '7-iron', targetShots: 3, carryMinYd: 140, carryMaxYd: 155 };

describe('drillSummary', () => {
  it('counts hits and averages carries', () => {
    const summary = drillSummary([
      { timestamp: 'a', carryYd: 148, hit: true },
      { timestamp: 'b', carryYd: 130, hit: false },
    ]);

    expect(summary.hits).toBe(1);
    expect(summary.avgCarryYd).toBeCloseTo(139, 5);
  });

  it('averages to zero for empty results', () => {
    expect(drillSummary([]).avgCarryYd).toBe(0);
  });
});

describe('drillCompletePayload', () => {
  it('maps the drill and results to the wire shape', () => {
    const payload = drillCompletePayload(drill, [
      { timestamp: 'a', carryYd: 148, hit: true },
      { timestamp: 'b', carryYd: 120, hit: false },
    ]);

    expect(payload).toEqual({
      club: '7-iron',
      targetShots: 3,
      carryMinYd: 140,
      carryMaxYd: 155,
      hits: 1,
      results: [
        { timestamp: 'a', carryYd: 148, hit: true },
        { timestamp: 'b', carryYd: 120, hit: false },
      ],
    });
  });
});

describe('DrillStatusBar', () => {
  it('renders nothing without an active drill', () => {
    drillState.drill = null;
    drillState.results = [];

    expect(renderToString(<DrillStatusBar />)).toBe('');
  });

  it('shows the window, per-shot dots, and progress while running', () => {
    drillState.drill = { club: '7-iron', targetShots: 3, carryMinYd: 140, carryMaxYd: 155 };
    drillState.results = [
      { timestamp: 'a', carryYd: 148, hit: true },
      { timestamp: 'b', carryYd: 120, hit: false },
    ];

    const html = renderToString(<DrillStatusBar />);

    expect(html).toContain('7 Iron');
    expect(html).toContain('140–155 yds');
    expect(html).toContain('drill-bar__dot--hit');
    expect(html).toContain('drill-bar__dot--miss');
    // One pending dot remains for the third target shot.
    expect(html.match(/class="drill-bar__dot"/g)).toHaveLength(1);
    expect(html).toContain('2/3');
    expect(html).toContain('1 hits');
    expect(html).toContain('Stop');
  });

  it('swaps the dots for a summary and Done once the target is reached', () => {
    drillState.drill = { club: 'driver', targetShots: 2, carryMinYd: 200, carryMaxYd: 250 };
    drillState.results = [
      { timestamp: 'a', carryYd: 220, hit: true },
      { timestamp: 'b', carryYd: 260, hit: false },
    ];

    const html = renderToString(<DrillStatusBar />);

    expect(html).toContain('1/2 in window');
    expect(html).toContain('avg 240');
    expect(html).toContain('Done');
    expect(html).not.toContain('drill-bar__dot');
    expect(html).not.toContain('Stop');
  });
});