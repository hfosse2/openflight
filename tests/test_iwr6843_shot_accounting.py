"""Tests for openflight.iwr6843.shot_accounting."""

from __future__ import annotations

import pytest

from openflight.iwr6843.session_facts import TriggerCounts
from openflight.iwr6843.shot_accounting import (
    FalseAcceptance,
    OpsShot,
    ReferenceShot,
    ShotFlags,
    build_funnel,
    end_to_end_coverage,
    false_acceptance,
    valid_capture_coverage,
)


def reference(
    *,
    vla=12.0,
    hla=-1.0,
    paired=True,
    vla_source="radar",
    hla_source="radar",
    practice=False,
) -> ReferenceShot:
    return ReferenceShot(
        vla_deg=vla,
        hla_deg=hla,
        paired=paired,
        displayed_vla_source=vla_source,
        displayed_hla_source=hla_source,
        practice_swing=practice,
    )


def ops(
    *,
    capture_present=True,
    capture_valid=True,
    onboard_vla=False,
    onboard_hla=False,
    host_vla=False,
    host_hla=False,
) -> OpsShot:
    return OpsShot(
        capture_present=capture_present,
        capture_valid=capture_valid,
        onboard_vla_accepted=onboard_vla,
        onboard_hla_accepted=onboard_hla,
        host_vla_accepted=host_vla,
        host_hla_accepted=host_hla,
    )


def flags(
    *,
    practice=False,
    vla_source=None,
    hla_source=None,
    onboard_vla=False,
    onboard_hla=False,
    host_vla=False,
    host_hla=False,
) -> ShotFlags:
    return ShotFlags(
        practice_swing=practice,
        displayed_vla_source=vla_source,
        displayed_hla_source=hla_source,
        onboard_vla_accepted=onboard_vla,
        onboard_hla_accepted=onboard_hla,
        host_vla_accepted=host_vla,
        host_hla_accepted=host_hla,
    )


class TestBuildFunnel:
    def test_counts_each_stage(self):
        funnel = build_funnel(
            reference_shots=10,
            ops_shots=[
                ops(capture_present=True, capture_valid=True),
                ops(capture_present=True, capture_valid=False),
                ops(capture_present=False, capture_valid=False),
            ],
            triggers=TriggerCounts(total=5, accepted=4, rejected=1),
        )
        assert funnel.reference_shots == 10
        assert funnel.ops_shots == 3
        assert funnel.triggers_total == 5
        assert funnel.triggers_accepted == 4
        assert funnel.triggers_rejected == 1
        assert funnel.matched_captures == 2
        assert funnel.valid_full_dumps == 1

    def test_empty_session_is_zeros(self):
        funnel = build_funnel(reference_shots=0, ops_shots=[], triggers=TriggerCounts())
        assert funnel == build_funnel(
            reference_shots=0, ops_shots=[], triggers=TriggerCounts(total=0, accepted=0, rejected=0)
        )
        assert funnel.valid_full_dumps == 0
        assert funnel.matched_captures == 0


class TestEndToEndCoverage:
    def test_radar_source_counts_toward_numerator(self):
        cov = end_to_end_coverage([reference(vla_source="radar", hla_source="radar")])
        assert cov.vla.published == 1
        assert cov.vla.eligible == 1
        assert cov.vla.ratio == pytest.approx(1.0)
        assert cov.hla.published == 1

    def test_estimated_and_camera_sources_do_not_count(self):
        cov = end_to_end_coverage(
            [
                reference(vla_source="estimated", hla_source="estimated"),
                reference(vla_source="camera", hla_source="camera"),
            ]
        )
        assert cov.vla.published == 0
        assert cov.vla.eligible == 2
        assert cov.vla.ratio == pytest.approx(0.0)

    def test_unpaired_reference_shot_is_eligible_but_not_published(self):
        # #2A: unpaired reference shots still count in the denominator.
        cov = end_to_end_coverage([reference(paired=False, vla_source=None, hla_source=None)])
        assert cov.vla.eligible == 1
        assert cov.vla.published == 0
        assert cov.vla.ratio == pytest.approx(0.0)

    def test_missing_oracle_excluded_and_reported(self):
        # #2A: a real shot whose oracle lacks the metric is not a radar failure.
        cov = end_to_end_coverage([reference(vla=None, hla=-1.0)])
        assert cov.vla.eligible == 0
        assert cov.vla.missing_oracle == 1
        assert cov.vla.ratio is None
        assert cov.hla.eligible == 1
        assert cov.hla.missing_oracle == 0

    def test_practice_excluded_and_counted(self):
        # #2A: practice swings leave the denominator and are reported.
        cov = end_to_end_coverage(
            [
                reference(practice=True, vla_source="radar"),
                reference(practice=False, vla_source="radar"),
            ]
        )
        assert cov.practice_excluded == 1
        assert cov.vla.eligible == 1
        assert cov.vla.published == 1

    def test_practice_excluded_before_missing_oracle(self):
        # A practice shot with a missing oracle value counts once, as practice.
        cov = end_to_end_coverage([reference(practice=True, vla=None)])
        assert cov.practice_excluded == 1
        assert cov.vla.missing_oracle == 0
        assert cov.vla.eligible == 0

    def test_mixed_cohort_ratios(self):
        cov = end_to_end_coverage(
            [
                reference(vla_source="radar"),  # published
                reference(vla_source="estimated"),  # eligible, not published
                reference(vla=None),  # missing oracle
                reference(practice=True),  # practice
            ]
        )
        assert cov.practice_excluded == 1
        assert cov.vla.eligible == 2
        assert cov.vla.published == 1
        assert cov.vla.missing_oracle == 1
        assert cov.vla.ratio == pytest.approx(0.5)

    def test_no_eligible_shots_gives_none_ratio(self):
        cov = end_to_end_coverage([])
        assert cov.vla.ratio is None
        assert cov.hla.ratio is None
        assert cov.practice_excluded == 0


class TestValidCaptureCoverage:
    def test_counts_accepted_over_valid_dumps(self):
        cov = valid_capture_coverage(
            [
                ops(capture_valid=True, onboard_vla=True, host_vla=True),
                ops(capture_valid=True, onboard_vla=False, host_vla=True),
                ops(capture_valid=False, onboard_vla=True),  # not a valid dump
            ]
        )
        assert cov.valid_dumps == 2
        assert cov.onboard_vla.accepted == 1
        assert cov.onboard_vla.denominator == 2
        assert cov.onboard_vla.ratio == pytest.approx(0.5)
        assert cov.host_vla.accepted == 2
        assert cov.host_vla.ratio == pytest.approx(1.0)

    def test_invalid_dumps_never_count(self):
        cov = valid_capture_coverage([ops(capture_valid=False, onboard_vla=True, host_hla=True)])
        assert cov.valid_dumps == 0
        assert cov.onboard_vla.accepted == 0
        assert cov.onboard_vla.ratio is None
        assert cov.host_hla.ratio is None


class TestFalseAcceptance:
    def test_counts_published_and_estimator_ghosts_on_practice_swings(self):
        result = false_acceptance(
            [
                flags(
                    practice=True,
                    vla_source="radar",
                    hla_source="radar",
                    onboard_vla=True,
                    onboard_hla=True,
                    host_vla=True,
                    host_hla=True,
                ),
                flags(practice=True, vla_source="estimated", hla_source="camera"),
                flags(
                    vla_source="radar",
                    hla_source="radar",
                    onboard_vla=True,
                    onboard_hla=True,
                    host_vla=True,
                    host_hla=True,
                ),
            ]
        )
        assert result == FalseAcceptance(
            practice_total=2,
            vla_published=1,
            hla_published=1,
            onboard_vla_accepted=1,
            onboard_hla_accepted=1,
            host_vla_accepted=1,
            host_hla_accepted=1,
        )

    def test_radar_source_counts_without_a_displayed_value(self):
        """Source-based, matching the frozen coverage numerator: a radar
        claim on a non-shot is a ghost even if no value was displayed."""
        result = false_acceptance([flags(practice=True, vla_source="radar")])
        assert result.vla_published == 1
        assert result.hla_published == 0

    def test_empty_session_is_zeros(self):
        assert false_acceptance([]) == FalseAcceptance(0, 0, 0, 0, 0, 0, 0)

    def test_per_metric_independence(self):
        cov = valid_capture_coverage([ops(capture_valid=True, onboard_hla=True, host_vla=False)])
        assert cov.onboard_hla.accepted == 1
        assert cov.onboard_vla.accepted == 0
        assert cov.host_vla.accepted == 0
