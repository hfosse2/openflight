import { useEffect } from 'react';
import { getClubName } from '../data/clubs';
import { useI18n } from '../i18n/useI18n';
import { socketService } from '../services/socketService';
import { useDrillStore } from '../stores/useDrillStore';
import { useUnitPreference } from '../state/useUnitPreference';
import { drillCompletePayload, drillSummary } from '../utils/drill';
import { formatDistance, getDistanceUnit } from '../utils/units';
import { PanelAction } from './panel/PanelAction';

/**
 * Kiosk-wide drill strip (Phase 5): target window, per-shot hit/miss dots,
 * and progress while the drill runs; a summary with a Done button once the
 * target shot count is reached. Rendered above the panel views, like the
 * IWR alert strip. On completion the summary is pushed to the server once
 * (the store's `recorded` flag guards against double emits) so it
 * round-trips through the session log.
 */
export function DrillStatusBar() {
  const { t } = useI18n();
  const { unitSystem } = useUnitPreference();
  const distanceUnit = getDistanceUnit(unitSystem);
  const drill = useDrillStore((state) => state.drill);
  const results = useDrillStore((state) => state.results);
  const recorded = useDrillStore((state) => state.recorded);
  const cancelDrill = useDrillStore((state) => state.cancelDrill);
  const markRecorded = useDrillStore((state) => state.markRecorded);

  useEffect(() => {
    if (!drill || recorded || results.length < drill.targetShots) return;
    socketService.recordDrillComplete(drillCompletePayload(drill, results));
    markRecorded();
  }, [drill, recorded, results, markRecorded]);

  if (!drill) return null;

  const complete = results.length >= drill.targetShots;
  const { hits, avgCarryYd } = drillSummary(results);

  return (
    <div className="drill-bar" role="status">
      <span className="drill-bar__label">{t('drill.active')}</span>
      <span className="drill-bar__club">{getClubName(drill.club)}</span>
      <span className="drill-bar__window">{`${drill.carryMinYd}–${drill.carryMaxYd} ${distanceUnit}`}</span>
      {complete ? (
        <>
          <span className="drill-bar__summary">
            {t('drill.summary', {
              hits,
              total: drill.targetShots,
              carry: formatDistance(avgCarryYd, unitSystem, 0),
            })}
          </span>
          <PanelAction variant="secondary" onClick={cancelDrill}>
            {t('drill.done')}
          </PanelAction>
        </>
      ) : (
        <>
          <span className="drill-bar__dots" aria-hidden="true">
            {results.map((result) => (
              <span
                key={result.timestamp}
                className={`drill-bar__dot drill-bar__dot--${result.hit ? 'hit' : 'miss'}`}
              />
            ))}
            {Array.from({ length: drill.targetShots - results.length }, (_, index) => (
              <span key={`pending-${index}`} className="drill-bar__dot" />
            ))}
          </span>
          <span className="drill-bar__progress">
            {`${t('drill.progress', { completed: results.length, total: drill.targetShots })} · ${t('drill.hits', { count: hits })}`}
          </span>
          <PanelAction variant="secondary" onClick={cancelDrill}>
            {t('drill.stop')}
          </PanelAction>
        </>
      )}
    </div>
  );
}