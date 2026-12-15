import { useMemo } from 'react';
import type { Shot } from '../../types/shot';
import {
  filterShotsByProfile,
  getSwingSpeedMph,
  getUniqueClubs,
  isSwingSpeedShot,
} from '../../types/shot';
import { useI18n } from '../../i18n/useI18n';
import { useUnitPreference } from '../../state/useUnitPreference';
import { formatSpeed, getSpeedUnit } from '../../utils/units';
import { PanelHeader } from './PanelHeader';
import { TrendChart } from './TrendChart';

interface TrendsPanelProps {
  shots: Shot[];
  profileId: string;
  profileName: string;
}

interface ClubTrends {
  club: string;
  shotCount: number;
  swingSpeed: boolean;
  speeds: number[];
  smashFactors: number[];
}

/**
 * Per-club trends over the session (design doc 7a extension, Phase 5):
 * ball (or swing) speed and smash factor as sparklines, newest value
 * emphasized. Shots stay in store order, which is chronological.
 */
export function TrendsPanel({ shots, profileId, profileName }: TrendsPanelProps) {
  const { t } = useI18n();
  const { unitSystem } = useUnitPreference();
  const speedUnit = getSpeedUnit(unitSystem);

  const profileShots = useMemo(() => filterShotsByProfile(shots, profileId), [shots, profileId]);
  const trends = useMemo<ClubTrends[]>(
    () =>
      getUniqueClubs(profileShots).map((club) => {
        const clubShots = profileShots.filter((shot) => shot.club === club);
        const swingSpeed = clubShots.length > 0 && clubShots.every(isSwingSpeedShot);
        return {
          club,
          shotCount: clubShots.length,
          swingSpeed,
          speeds: swingSpeed
            ? clubShots.map(getSwingSpeedMph)
            : clubShots.map((shot) => shot.ball_speed_mph),
          smashFactors: clubShots
            .map((shot) => shot.smash_factor)
            .filter((value): value is number => value !== null),
        };
      }),
    [profileShots]
  );

  const speedReadout = (values: number[]) => {
    const last = values[values.length - 1];
    const avg = values.reduce((sum, value) => sum + value, 0) / values.length;
    return (
      <span className="trends-panel__readout">
        <strong>{formatSpeed(last, unitSystem, 1)}</strong>
        <span> {speedUnit}</span>
        <span className="trends-panel__avg">
          {t('trends.avg')} {formatSpeed(avg, unitSystem, 1)} {speedUnit}
        </span>
      </span>
    );
  };

  return (
    <div className="panel">
      <PanelHeader title={t('nav.trends')} subtitle={profileName} />
      <div className="panel__body trends-panel">
        {trends.length === 0 ? (
          <div className="panel__body--empty">
            <span className="panel__empty-title">{t('trends.noShots')}</span>
            <span className="panel__empty-detail">{t('trends.noShotsDetail')}</span>
          </div>
        ) : (
          trends.map((trend) => {
            const speedLabel = trend.swingSpeed ? t('trends.swingSpeed') : t('trends.ballSpeed');
            const countLabel = trend.swingSpeed
              ? t('metric.swingsCount', { count: trend.shotCount })
              : trend.shotCount === 1
                ? t('trends.shot', { count: trend.shotCount })
                : t('trends.shots', { count: trend.shotCount });
            return (
              <section className="trends-panel__club" key={trend.club}>
                <div className="trends-panel__club-header">
                  <span className="trends-panel__club-name">{trend.club.toUpperCase()}</span>
                  <span className="trends-panel__club-count">{countLabel}</span>
                </div>
                <div className="trends-panel__row">
                  <span className="trends-panel__metric">{speedLabel}</span>
                  <TrendChart
                    values={trend.speeds}
                    ariaLabel={t('trends.plot', { metric: speedLabel })}
                  />
                  {speedReadout(trend.speeds)}
                </div>
                {!trend.swingSpeed && trend.smashFactors.length > 0 ? (
                  <div className="trends-panel__row">
                    <span className="trends-panel__metric">{t('trends.smash')}</span>
                    <TrendChart
                      values={trend.smashFactors}
                      ariaLabel={t('trends.plot', { metric: t('trends.smash') })}
                    />
                    <span className="trends-panel__readout">
                      <strong>
                        {trend.smashFactors[trend.smashFactors.length - 1].toFixed(2)}
                      </strong>
                      <span className="trends-panel__avg">
                        {t('trends.avg')}{' '}
                        {(
                          trend.smashFactors.reduce((sum, value) => sum + value, 0) /
                          trend.smashFactors.length
                        ).toFixed(2)}
                      </span>
                    </span>
                  </div>
                ) : null}
              </section>
            );
          })
        )}
      </div>
    </div>
  );
}