"""Funnel and coverage accounting for IWR6843 launch-angle acceptance (§14.4).

Pure, testable primitives: they count shots and compute coverage ratios from
structured records; they do no file I/O and no parsing. The orchestration that
joins session logs, the oracle export, and the clock pairing lives in the
analysis script; this module holds the definitions so they are unit-testable.

Definitions frozen with the reviewer (plan §5.3 gate table and §14.4):

- End-to-end coverage denominator: real (non-practice) reference shots whose
  oracle carries a value for the metric. Unpaired reference shots still count
  (the radar should have measured them); practice swings and missing-oracle
  shots are excluded from the denominator and reported separately, so they
  never become radar failures and never vanish from the accounting.
- End-to-end coverage numerator: those whose displayed angle source is
  ``"radar"`` — a genuine measurement. Estimated, camera, and null sources do
  not count.
- Valid-capture coverage is reported separately from end-to-end: it asks what
  fraction of *valid full dumps* an estimator accepted, with the valid dump as
  the denominator rather than the reference shot.
- Non-shot false acceptance (§5.3): practice swings are counted, and the
  ghosts published or estimated on them, so a high coverage number is never
  taken as acceptance while ghosts exist. The practice flag is the only
  non-shot classification session logs carry; waggles and walking that
  never became OPS shots appear only as triggers.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from openflight.iwr6843.session_facts import TriggerCounts

# The only displayed-angle source that counts as a genuine measurement.
RADAR_SOURCE = "radar"


@dataclass(frozen=True)
class ReferenceShot:
    """One oracle (reference) shot for end-to-end coverage, with its paired
    OPS facts. ``displayed_*`` are ``None`` when the shot never paired with an
    OPS shot; ``practice_swing`` mirrors the session log's flag, so an
    unpaired session shot can carry it too."""

    vla_deg: float | None
    hla_deg: float | None
    paired: bool
    displayed_vla_source: str | None = None
    displayed_hla_source: str | None = None
    practice_swing: bool = False


@dataclass(frozen=True)
class OpsShot:
    """One OPS shot for the funnel and valid-capture coverage. The acceptance
    flags are decided by the orchestration (onboard metric label / host
    status); this module only counts them."""

    capture_present: bool
    capture_valid: bool
    onboard_vla_accepted: bool = False
    onboard_hla_accepted: bool = False
    host_vla_accepted: bool = False
    host_hla_accepted: bool = False


@dataclass(frozen=True)
class ShotFlags:
    """One session shot's flags for the false-acceptance control: the
    practice flag, the per-angle displayed sources, and the per-angle
    estimator acceptance flags. The orchestration derives them from the
    logged block; this module only counts them."""

    practice_swing: bool
    displayed_vla_source: str | None = None
    displayed_hla_source: str | None = None
    onboard_vla_accepted: bool = False
    onboard_hla_accepted: bool = False
    host_vla_accepted: bool = False
    host_hla_accepted: bool = False


@dataclass(frozen=True)
class ShotFunnel:
    """The §14.4 stage counts. Reference and OPS shots are different
    populations joined by the pairing, so they are counted independently."""

    reference_shots: int
    ops_shots: int
    triggers_total: int
    triggers_accepted: int
    triggers_rejected: int
    matched_captures: int
    valid_full_dumps: int


@dataclass(frozen=True)
class MetricCoverage:
    """End-to-end coverage for one metric (VLA or HLA)."""

    eligible: int  # denominator: real shots with a valid oracle value
    published: int  # numerator: those with a radar-sourced displayed angle
    missing_oracle: int  # excluded: real shots whose oracle lacks this metric
    ratio: float | None  # published / eligible, None when eligible == 0


@dataclass(frozen=True)
class EndToEndCoverage:
    """§5.3 end-to-end coverage, per metric, plus the practice exclusion."""

    practice_excluded: int
    vla: MetricCoverage
    hla: MetricCoverage


@dataclass(frozen=True)
class EstimatorCoverage:
    """How many valid full dumps one estimator accepted for one metric."""

    accepted: int
    denominator: int
    ratio: float | None


@dataclass(frozen=True)
class ValidCaptureCoverage:
    """Estimator coverage over valid full dumps, reported separately from
    end-to-end coverage (§5.3)."""

    valid_dumps: int
    onboard_vla: EstimatorCoverage
    onboard_hla: EstimatorCoverage
    host_vla: EstimatorCoverage
    host_hla: EstimatorCoverage


@dataclass(frozen=True)
class FalseAcceptance:
    """Non-shot false acceptance (§5.3), counted over practice swings.
    ``*_published`` are radar-sourced displayed angles — ghosts the kiosk
    published; ``onboard_*``/``host_*`` are estimates the estimators accepted
    on them, whether or not the kiosk displayed them."""

    practice_total: int
    vla_published: int
    hla_published: int
    onboard_vla_accepted: int
    onboard_hla_accepted: int
    host_vla_accepted: int
    host_hla_accepted: int


def build_funnel(
    *, reference_shots: int, ops_shots: Sequence[OpsShot], triggers: TriggerCounts
) -> ShotFunnel:
    """Assemble the §14.4 stage counts from the OPS-shot records and the
    session's trigger counts."""
    return ShotFunnel(
        reference_shots=reference_shots,
        ops_shots=len(ops_shots),
        triggers_total=triggers.total,
        triggers_accepted=triggers.accepted,
        triggers_rejected=triggers.rejected,
        matched_captures=sum(1 for shot in ops_shots if shot.capture_present),
        valid_full_dumps=sum(1 for shot in ops_shots if shot.capture_valid),
    )


def _metric_coverage(
    shots: Sequence[ReferenceShot],
    oracle_value: Callable[[ReferenceShot], float | None],
    displayed_source: Callable[[ReferenceShot], str | None],
) -> MetricCoverage:
    """End-to-end coverage for one metric over already-practice-excluded shots."""
    missing_oracle = sum(1 for shot in shots if oracle_value(shot) is None)
    eligible = [shot for shot in shots if oracle_value(shot) is not None]
    published = sum(1 for shot in eligible if displayed_source(shot) == RADAR_SOURCE)
    return MetricCoverage(
        eligible=len(eligible),
        published=published,
        missing_oracle=missing_oracle,
        ratio=published / len(eligible) if eligible else None,
    )


def end_to_end_coverage(shots: Sequence[ReferenceShot]) -> EndToEndCoverage:
    """§5.3 end-to-end coverage. Practice swings are excluded first (and
    counted); among the rest, a shot is eligible when its oracle carries a
    value for the metric and published when its displayed source is radar."""
    clean = [shot for shot in shots if not shot.practice_swing]
    return EndToEndCoverage(
        practice_excluded=len(shots) - len(clean),
        vla=_metric_coverage(clean, lambda s: s.vla_deg, lambda s: s.displayed_vla_source),
        hla=_metric_coverage(clean, lambda s: s.hla_deg, lambda s: s.displayed_hla_source),
    )


def _estimator_coverage(
    shots: Sequence[OpsShot], accepted: Callable[[OpsShot], bool]
) -> EstimatorCoverage:
    denominator = len(shots)
    count = sum(1 for shot in shots if accepted(shot))
    return EstimatorCoverage(
        accepted=count,
        denominator=denominator,
        ratio=count / denominator if denominator else None,
    )


def valid_capture_coverage(shots: Sequence[OpsShot]) -> ValidCaptureCoverage:
    """Estimator coverage over the valid full dumps, per estimator and metric."""
    valid = [shot for shot in shots if shot.capture_valid]
    return ValidCaptureCoverage(
        valid_dumps=len(valid),
        onboard_vla=_estimator_coverage(valid, lambda s: s.onboard_vla_accepted),
        onboard_hla=_estimator_coverage(valid, lambda s: s.onboard_hla_accepted),
        host_vla=_estimator_coverage(valid, lambda s: s.host_vla_accepted),
        host_hla=_estimator_coverage(valid, lambda s: s.host_hla_accepted),
    )


def false_acceptance(shots: Sequence[ShotFlags]) -> FalseAcceptance:
    """Count the ghosts on practice swings. The displayed-source counts use
    the same source-based criterion as the frozen coverage numerator, so a
    radar claim is a ghost even without a displayed value."""
    practice = [shot for shot in shots if shot.practice_swing]
    return FalseAcceptance(
        practice_total=len(practice),
        vla_published=sum(1 for s in practice if s.displayed_vla_source == RADAR_SOURCE),
        hla_published=sum(1 for s in practice if s.displayed_hla_source == RADAR_SOURCE),
        onboard_vla_accepted=sum(1 for s in practice if s.onboard_vla_accepted),
        onboard_hla_accepted=sum(1 for s in practice if s.onboard_hla_accepted),
        host_vla_accepted=sum(1 for s in practice if s.host_vla_accepted),
        host_hla_accepted=sum(1 for s in practice if s.host_hla_accepted),
    )


__all__ = [
    "RADAR_SOURCE",
    "EndToEndCoverage",
    "EstimatorCoverage",
    "FalseAcceptance",
    "MetricCoverage",
    "OpsShot",
    "ReferenceShot",
    "ShotFlags",
    "ShotFunnel",
    "ValidCaptureCoverage",
    "build_funnel",
    "end_to_end_coverage",
    "false_acceptance",
    "valid_capture_coverage",
]
