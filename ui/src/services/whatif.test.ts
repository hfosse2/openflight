import { afterEach, describe, expect, it, vi } from 'vitest';
import { runWhatIf, WhatIfRequestError, type WhatIfReport } from './whatif';

const BASELINE_ROW = {
  carry_yd: 244.6,
  apex_yd: 27.2,
  lateral_yd: 0,
  total_yd: 269.3,
  flight_s: 6.12,
  landing_speed_mph: 64.3,
  landing_angle_deg: 34.3,
};

const REPORT: WhatIfReport = {
  base: {
    ball_speed_mph: 150,
    launch_angle_v: 12,
    launch_angle_h: 0,
    spin_rpm: 2500,
    spin_axis_deg: 0,
  },
  air_density: 1.225,
  baseline: { ...BASELINE_ROW },
  sweeps: {
    spin: {
      unit: 'rpm',
      label: 'Spin',
      results: [{ offset: 0, ...BASELINE_ROW }],
    },
  },
};

const BASE = {
  ball_speed_mph: 150,
  launch_angle_v: 12,
  launch_angle_h: 0,
  spin_rpm: 2500,
  spin_axis_deg: 0,
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('runWhatIf', () => {
  it('posts the base and sweeps to /api/whatif and returns the report', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => REPORT });
    vi.stubGlobal('fetch', fetchMock);

    const report = await runWhatIf(BASE, [['spin', -500, 500, 250]]);

    expect(fetchMock).toHaveBeenCalledWith(
      'http://localhost:8080/api/whatif',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({ base: BASE, sweeps: [['spin', -500, 500, 250]] }),
      })
    );
    expect(report.baseline.carry_yd).toBe(244.6);
    expect(report.sweeps.spin.results).toHaveLength(1);
  });

  it('includes air_density only when given', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => REPORT });
    vi.stubGlobal('fetch', fetchMock);

    await runWhatIf(BASE, [], 1.0);
    expect(JSON.parse(fetchMock.mock.calls[0][1].body).air_density).toBe(1.0);

    await runWhatIf(BASE, []);
    expect('air_density' in JSON.parse(fetchMock.mock.calls[1][1].body)).toBe(false);
  });

  it('surfaces the server error message', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({ ok: false, json: async () => ({ error: 'Unknown sweep parameter' }) })
    );

    await expect(runWhatIf(BASE, [['bogus', 0, 10, 1]])).rejects.toEqual(
      new WhatIfRequestError('Unknown sweep parameter')
    );
  });

  it('rejects an incomplete report', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ baseline: {} }) }));

    await expect(runWhatIf(BASE, [])).rejects.toEqual(new WhatIfRequestError('The what-if response was incomplete'));
  });

  it('turns a network failure into user feedback', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));

    await expect(runWhatIf(BASE, [])).rejects.toEqual(new WhatIfRequestError('Could not reach the what-if service'));
  });
});
