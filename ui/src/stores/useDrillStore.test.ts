import { beforeEach, describe, expect, it } from 'vitest';
import type { Shot } from '../types/shot';
import { useDrillStore } from './useDrillStore';

const drill = { club: '7-iron', targetShots: 3, carryMinYd: 140, carryMaxYd: 155 };

const shot = (overrides: Partial<Shot> = {}): Shot =>
  ({
    mode: 'rolling-buffer',
    ball_speed_mph: 100,
    club: '7-iron',
    estimated_carry_yards: 150,
    carry_spin_adjusted: null,
    timestamp: '2026-08-23T12:00:00Z',
    ...overrides,
  }) as Shot;

describe('useDrillStore', () => {
  beforeEach(() => {
    useDrillStore.setState({ drill: null, results: [] });
  });

  it('scores a shot inside the carry window as a hit', () => {
    useDrillStore.getState().startDrill(drill);
    useDrillStore.getState().recordShot(shot({ carry_spin_adjusted: 148 }));

    const { results } = useDrillStore.getState();
    expect(results).toHaveLength(1);
    expect(results[0].hit).toBe(true);
    expect(results[0].carryYd).toBe(148);
  });

  it('scores shots outside the window as misses, boundaries inclusive', () => {
    useDrillStore.getState().startDrill({ ...drill, targetShots: 4 });
    useDrillStore.getState().recordShot(shot({ carry_spin_adjusted: 139.9 }));
    useDrillStore.getState().recordShot(shot({ carry_spin_adjusted: 140, timestamp: 'b' }));
    useDrillStore.getState().recordShot(shot({ carry_spin_adjusted: 155, timestamp: 'c' }));
    useDrillStore.getState().recordShot(shot({ carry_spin_adjusted: 155.1, timestamp: 'd' }));

    expect(useDrillStore.getState().results.map((r) => r.hit)).toEqual([false, true, true, false]);
  });

  it('falls back to the table carry when the simulator did not run', () => {
    useDrillStore.getState().startDrill(drill);
    useDrillStore.getState().recordShot(shot({ carry_spin_adjusted: null, estimated_carry_yards: 160 }));

    const [result] = useDrillStore.getState().results;
    expect(result.carryYd).toBe(160);
    expect(result.hit).toBe(false);
  });

  it('ignores other clubs, swing-speed swings, and shots past the target', () => {
    useDrillStore.getState().startDrill(drill);
    useDrillStore.getState().recordShot(shot({ club: 'driver' }));
    useDrillStore.getState().recordShot(shot({ mode: 'swing-speed', club: '7-iron' }));
    for (const timestamp of ['a', 'b', 'c']) {
      useDrillStore.getState().recordShot(shot({ timestamp }));
    }
    // A fourth matching shot arrives after the target of 3 is reached.
    useDrillStore.getState().recordShot(shot({ timestamp: 'd' }));

    const { results } = useDrillStore.getState();
    expect(results).toHaveLength(3);
    expect(results.every((r) => r.timestamp !== 'd')).toBe(true);
  });

  it('ignores shots without a carry estimate', () => {
    useDrillStore.getState().startDrill(drill);
    useDrillStore.getState().recordShot(
      shot({ carry_spin_adjusted: null, estimated_carry_yards: undefined })
    );

    expect(useDrillStore.getState().results).toHaveLength(0);
  });

  it('tracks the recorded flag across lifecycle transitions', () => {
    expect(useDrillStore.getState().recorded).toBe(false);
    useDrillStore.getState().startDrill(drill);
    useDrillStore.getState().recordShot(shot());
    useDrillStore.getState().markRecorded();
    expect(useDrillStore.getState().recorded).toBe(true);

    useDrillStore.getState().startDrill({ ...drill, targetShots: 5 });
    expect(useDrillStore.getState().recorded).toBe(false);

    useDrillStore.getState().recordShot(shot());
    useDrillStore.getState().markRecorded();
    useDrillStore.getState().cancelDrill();
    expect(useDrillStore.getState().recorded).toBe(false);
  });

  it('does nothing without an active drill', () => {
    useDrillStore.getState().recordShot(shot());

    expect(useDrillStore.getState().results).toHaveLength(0);
  });

  it('resets results when a new drill starts and clears on cancel', () => {
    useDrillStore.getState().startDrill(drill);
    useDrillStore.getState().recordShot(shot());
    useDrillStore.getState().startDrill({ ...drill, targetShots: 5 });
    expect(useDrillStore.getState().results).toHaveLength(0);
    expect(useDrillStore.getState().drill?.targetShots).toBe(5);

    useDrillStore.getState().recordShot(shot());
    useDrillStore.getState().cancelDrill();
    expect(useDrillStore.getState().drill).toBeNull();
    expect(useDrillStore.getState().results).toHaveLength(0);
  });
});