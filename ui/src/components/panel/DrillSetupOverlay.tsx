import { useState } from 'react';
import { ALL_CLUBS } from '../../data/clubs';
import { useI18n } from '../../i18n/useI18n';
import { useDrillStore } from '../../stores/useDrillStore';
import { useUnitPreference } from '../../state/useUnitPreference';
import { getDistanceUnit } from '../../utils/units';
import { PanelAction } from './PanelAction';

const MIN_TARGET_SHOTS = 3;
const MAX_TARGET_SHOTS = 30;
const CARRY_STEP_YD = 5;
const MIN_CARRY_YD = 0;
const MAX_CARRY_YD = 400;

interface DrillSetupOverlayProps {
  onClose: () => void;
}

/**
 * Drill setup (Phase 5): club + target shot count + carry window, with
 * kiosk-friendly steppers instead of numeric input. Starting a drill resets
 * any previous one.
 */
export function DrillSetupOverlay({ onClose }: DrillSetupOverlayProps) {
  const { t } = useI18n();
  const { unitSystem } = useUnitPreference();
  const distanceUnit = getDistanceUnit(unitSystem);
  const startDrill = useDrillStore((state) => state.startDrill);

  const [club, setClub] = useState('7-iron');
  const [targetShots, setTargetShots] = useState(10);
  const [carryMin, setCarryMin] = useState(140);
  const [carryMax, setCarryMax] = useState(155);

  const stepTarget = (delta: number) =>
    setTargetShots((current) =>
      Math.min(MAX_TARGET_SHOTS, Math.max(MIN_TARGET_SHOTS, current + delta))
    );
  // The window keeps a CARRY_STEP_YD gap: each bound chases the other.
  const stepCarryMin = (delta: number) =>
    setCarryMin((current) => {
      const next = Math.min(MAX_CARRY_YD - CARRY_STEP_YD, Math.max(MIN_CARRY_YD, current + delta));
      return Math.min(next, carryMax - CARRY_STEP_YD);
    });
  const stepCarryMax = (delta: number) =>
    setCarryMax((current) => {
      const next = Math.min(MAX_CARRY_YD, Math.max(MIN_CARRY_YD + CARRY_STEP_YD, current + delta));
      return Math.max(next, carryMin + CARRY_STEP_YD);
    });

  const start = () => {
    startDrill({ club, targetShots, carryMinYd: carryMin, carryMaxYd: carryMax });
    onClose();
  };

  return (
    <div className="drill-overlay" role="dialog" aria-modal="true" aria-label={t('drill.title')}>
      <div className="drill-overlay__header">
        <span className="drill-overlay__title">{t('drill.title')}</span>
        <button type="button" className="drill-overlay__close" onClick={onClose} aria-label={t('drill.close')}>
          ✕
        </button>
      </div>

      <div className="drill-overlay__body">
        <section className="drill-overlay__section">
          <span className="drill-overlay__label">{t('drill.club')}</span>
          <div className="drill-overlay__clubs" role="group" aria-label={t('drill.club')}>
            {ALL_CLUBS.map((entry) => (
              <button
                key={entry.id}
                type="button"
                className={`drill-overlay__club${entry.id === club ? ' drill-overlay__club--selected' : ''}`}
                aria-pressed={entry.id === club}
                onClick={() => setClub(entry.id)}
              >
                {entry.name}
              </button>
            ))}
          </div>
        </section>

        <section className="drill-overlay__section">
          <span className="drill-overlay__label">{t('drill.target')}</span>
          <div className="drill-overlay__stepper" role="group" aria-label={t('drill.target')}>
            <PanelAction variant="secondary" onClick={() => stepTarget(-1)} aria-label={t('drill.decrease')}>
              −
            </PanelAction>
            <span className="drill-overlay__value">{targetShots}</span>
            <PanelAction variant="secondary" onClick={() => stepTarget(1)} aria-label={t('drill.increase')}>
              +
            </PanelAction>
          </div>
        </section>

        <section className="drill-overlay__section">
          <span className="drill-overlay__label">{t('drill.carry')}</span>
          <div className="drill-overlay__steppers">
            <div className="drill-overlay__stepper" role="group" aria-label={t('drill.carryMin')}>
              <PanelAction variant="secondary" onClick={() => stepCarryMin(-CARRY_STEP_YD)} aria-label={t('drill.decrease')}>
                −
              </PanelAction>
              <span className="drill-overlay__value">{carryMin}</span>
              <PanelAction variant="secondary" onClick={() => stepCarryMin(CARRY_STEP_YD)} aria-label={t('drill.increase')}>
                +
              </PanelAction>
            </div>
            <span className="drill-overlay__dash">–</span>
            <div className="drill-overlay__stepper" role="group" aria-label={t('drill.carryMax')}>
              <PanelAction variant="secondary" onClick={() => stepCarryMax(-CARRY_STEP_YD)} aria-label={t('drill.decrease')}>
                −
              </PanelAction>
              <span className="drill-overlay__value">{carryMax}</span>
              <PanelAction variant="secondary" onClick={() => stepCarryMax(CARRY_STEP_YD)} aria-label={t('drill.increase')}>
                +
              </PanelAction>
            </div>
            <span className="drill-overlay__unit">{distanceUnit}</span>
          </div>
        </section>
      </div>

      <div className="drill-overlay__footer">
        <PanelAction variant="secondary" onClick={onClose}>
          {t('drill.cancel')}
        </PanelAction>
        <PanelAction variant="primary" onClick={start}>
          {t('drill.start')}
        </PanelAction>
      </div>
    </div>
  );
}