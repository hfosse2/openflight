import { useMemo, useState } from 'react';
import { useI18n } from '../../i18n/useI18n';
import { runWhatIf, WhatIfRequestError, type WhatIfReport, type WhatIfSweepSpec } from '../../services/whatif';
import { useUnitPreference } from '../../state/useUnitPreference';
import { buildCoachInsights } from '../../types/coach';
import type { Shot } from '../../types/shot';
import { formatDistance, getDistanceUnit } from '../../utils/units';
import { PanelAction } from './PanelAction';
import { PanelHeader } from './PanelHeader';

interface AnalysisPanelProps {
  shots: Shot[];
  profileName: string;
}

type SweepParam = 'spin' | 'launch' | 'hlaunch' | 'speed' | 'axis';

const SWEEP_PARAMS: ReadonlyArray<{ id: SweepParam; label: string }> = [
  { id: 'spin', label: 'Spin' },
  { id: 'launch', label: 'Launch' },
  { id: 'hlaunch', label: 'H-launch' },
  { id: 'speed', label: 'Speed' },
  { id: 'axis', label: 'Axis' },
];

/** Sensible default offset ranges per parameter, mirroring the CLI sandbox. */
const SWEEP_DEFAULTS: Record<SweepParam, { from: number; to: number; step: number }> = {
  spin: { from: -500, to: 500, step: 250 },
  launch: { from: -3, to: 3, step: 1.5 },
  hlaunch: { from: -3, to: 3, step: 1.5 },
  speed: { from: -10, to: 10, step: 5 },
  axis: { from: -5, to: 5, step: 2.5 },
};

function hasLaunchConditions(shot: Shot): boolean {
  return (
    shot.ball_speed_mph > 0 &&
    shot.launch_angle_vertical !== null &&
    shot.spin_rpm !== null &&
    Number.isFinite(shot.launch_angle_vertical) &&
    Number.isFinite(shot.spin_rpm)
  );
}

function signed(value: string): string {
  return value.startsWith('-') ? value : `+${value}`;
}

/**
 * The sweep results table: baseline row plus one row per offset. Exported for
 * direct testing; distances arrive in yards from the server and are converted
 * for display.
 */
export function WhatIfTable({ report, sweepParam }: { report: WhatIfReport; sweepParam: SweepParam }) {
  const { t } = useI18n();
  const { unitSystem } = useUnitPreference();
  const fmtDist = (yards: number, digits = 0) => formatDistance(yards, unitSystem, digits);

  const sweep = report.sweeps[sweepParam];
  if (!sweep) return null;
  const baseCarry = report.baseline.carry_yd;

  return (
    <table className="analysis-panel__table">
      <thead>
        <tr>
          <th>{t('analysis.offset')}</th>
          <th>{t('analysis.carry')}</th>
          <th>{t('analysis.delta')}</th>
          <th>{t('analysis.apex')}</th>
          <th>{t('analysis.lateral')}</th>
          <th>{t('analysis.total')}</th>
          <th>{t('analysis.flight')}</th>
        </tr>
      </thead>
      <tbody>
        <tr className="analysis-panel__row--baseline">
          <td>{t('analysis.baseline')}</td>
          <td>{fmtDist(baseCarry)}</td>
          <td>—</td>
          <td>{fmtDist(report.baseline.apex_yd)}</td>
          <td>{signed(fmtDist(report.baseline.lateral_yd))}</td>
          <td>{fmtDist(report.baseline.total_yd)}</td>
          <td>{report.baseline.flight_s.toFixed(2)}s</td>
        </tr>
        {sweep.results.map((row) => (
          <tr key={row.offset}>
            <td>
              {signed(String(row.offset))} {sweep.unit}
            </td>
            <td>{fmtDist(row.carry_yd)}</td>
            <td>{signed(fmtDist(row.carry_yd - baseCarry, 1))}</td>
            <td>{fmtDist(row.apex_yd)}</td>
            <td>{signed(fmtDist(row.lateral_yd))}</td>
            <td>{fmtDist(row.total_yd)}</td>
            <td>{row.flight_s.toFixed(2)}s</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/**
 * Analysis tab: the session coach (patterns over the shots in the store) plus
 * the what-if sandbox (re-simulate a shot through the server's physics with
 * one parameter perturbed at a time). The coach is pure client-side; the
 * what-if needs the server because the physics lives in openflight.ballistics.
 */
export function AnalysisPanel({ shots, profileName }: AnalysisPanelProps) {
  const { t } = useI18n();
  const { unitSystem } = useUnitPreference();
  const distanceUnit = getDistanceUnit(unitSystem);

  const insights = useMemo(() => buildCoachInsights(shots, unitSystem), [shots, unitSystem]);

  // --- What-if state -----------------------------------------------------
  const eligibleShots = useMemo(() => shots.filter(hasLaunchConditions), [shots]);
  const [selectedTs, setSelectedTs] = useState<string | null>(null);
  const [sweepParam, setSweepParam] = useState<SweepParam>('spin');
  const [rangeFrom, setRangeFrom] = useState(String(SWEEP_DEFAULTS.spin.from));
  const [rangeTo, setRangeTo] = useState(String(SWEEP_DEFAULTS.spin.to));
  const [rangeStep, setRangeStep] = useState(String(SWEEP_DEFAULTS.spin.step));
  const [report, setReport] = useState<WhatIfReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);

  const selectedShot =
    eligibleShots.find((shot) => shot.timestamp === selectedTs) ?? eligibleShots[eligibleShots.length - 1] ?? null;

  const selectParam = (param: SweepParam) => {
    setSweepParam(param);
    setRangeFrom(String(SWEEP_DEFAULTS[param].from));
    setRangeTo(String(SWEEP_DEFAULTS[param].to));
    setRangeStep(String(SWEEP_DEFAULTS[param].step));
    setReport(null);
    setError(null);
  };

  const handleRun = async () => {
    if (!selectedShot) return;
    const from = Number.parseFloat(rangeFrom);
    const to = Number.parseFloat(rangeTo);
    const step = Number.parseFloat(rangeStep);
    if (!Number.isFinite(from) || !Number.isFinite(to) || !Number.isFinite(step) || step <= 0) {
      setError(t('analysis.rangeError'));
      setReport(null);
      return;
    }
    setRunning(true);
    setError(null);
    try {
      const result = await runWhatIf(
        {
          ball_speed_mph: selectedShot.ball_speed_mph,
          launch_angle_v: selectedShot.launch_angle_vertical as number,
          launch_angle_h: selectedShot.launch_angle_horizontal ?? 0,
          spin_rpm: selectedShot.spin_rpm as number,
          spin_axis_deg: selectedShot.spin_axis_deg ?? 0,
        },
        [[sweepParam, from, to, step] as WhatIfSweepSpec]
      );
      setReport(result);
    } catch (err) {
      if ((err as { name?: string }).name === 'AbortError') return;
      setError(err instanceof WhatIfRequestError ? err.message : t('analysis.errorGeneric'));
      setReport(null);
    } finally {
      setRunning(false);
    }
  };

  const fmtDist = (yards: number, digits = 0) => formatDistance(yards, unitSystem, digits);

  return (
    <div className="panel">
      <PanelHeader title={t('nav.analysis')} subtitle={profileName} />
      <div className="panel__body analysis-panel">
        <section className="analysis-panel__section">
          <h2 className="analysis-panel__heading">{t('coach.heading')}</h2>
          {insights.length === 0 ? (
            <div className="analysis-panel__empty">
              <span className="analysis-panel__empty-title">{t('coach.empty')}</span>
              <span className="analysis-panel__empty-detail">{t('coach.emptyDetail')}</span>
            </div>
          ) : (
            <ul className="analysis-panel__insights">
              {insights.map((insight) => (
                <li key={insight.id} className="analysis-panel__insight">
                  {insight.text}
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="analysis-panel__section">
          <h2 className="analysis-panel__heading">{t('analysis.heading')}</h2>
          <p className="analysis-panel__detail">{t('analysis.detail')}</p>
          {eligibleShots.length === 0 ? (
            <div className="analysis-panel__empty">
              <span className="analysis-panel__empty-title">{t('analysis.noEligible')}</span>
              <span className="analysis-panel__empty-detail">{t('analysis.noEligibleDetail')}</span>
            </div>
          ) : (
            <>
              <div className="analysis-panel__controls">
                <label className="analysis-panel__field analysis-panel__field--shot">
                  <span>{t('analysis.baseShot')}</span>
                  <select
                    value={selectedShot?.timestamp ?? ''}
                    onChange={(event) => {
                      setSelectedTs(event.target.value);
                      setReport(null);
                      setError(null);
                    }}
                  >
                    {eligibleShots.map((shot, index) => (
                      <option key={shot.timestamp} value={shot.timestamp}>
                        {t('analysis.shotOption', {
                          number: String(shot.shot_number ?? index + 1),
                          club: shot.club,
                          carry: fmtDist(shot.estimated_carry_yards),
                          unit: distanceUnit,
                        })}
                      </option>
                    ))}
                  </select>
                </label>

                <div className="analysis-panel__field">
                  <span>{t('analysis.sweepParam')}</span>
                  <div className="analysis-panel__chips" role="group" aria-label={t('analysis.sweepParam')}>
                    {SWEEP_PARAMS.map((param) => (
                      <button
                        key={param.id}
                        type="button"
                        className={`panel-chip${sweepParam === param.id ? ' panel-chip--active' : ''}`}
                        aria-pressed={sweepParam === param.id}
                        onClick={() => selectParam(param.id)}
                      >
                        {param.label}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="analysis-panel__range">
                  <label className="analysis-panel__field">
                    <span>{t('analysis.rangeFrom')}</span>
                    <input
                      type="number"
                      inputMode="decimal"
                      value={rangeFrom}
                      onChange={(event) => setRangeFrom(event.target.value)}
                    />
                  </label>
                  <label className="analysis-panel__field">
                    <span>{t('analysis.rangeTo')}</span>
                    <input
                      type="number"
                      inputMode="decimal"
                      value={rangeTo}
                      onChange={(event) => setRangeTo(event.target.value)}
                    />
                  </label>
                  <label className="analysis-panel__field">
                    <span>{t('analysis.rangeStep')}</span>
                    <input
                      type="number"
                      inputMode="decimal"
                      value={rangeStep}
                      onChange={(event) => setRangeStep(event.target.value)}
                    />
                  </label>
                </div>

                <PanelAction onClick={() => void handleRun()} disabled={running || !selectedShot}>
                  {running ? t('analysis.running') : t('analysis.run')}
                </PanelAction>
              </div>

              {error ? (
                <p className="analysis-panel__error" role="alert">
                  {error}
                </p>
              ) : null}
              {report ? <WhatIfTable report={report} sweepParam={sweepParam} /> : null}
            </>
          )}
        </section>
      </div>
    </div>
  );
}
