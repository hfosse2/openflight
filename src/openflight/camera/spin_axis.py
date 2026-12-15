"""Experimental spin-axis proxy from post-launch image-plane curvature.

The camera cannot measure spin-axis tilt directly. What it can see is the
bend of the ball path after launch: a tilted spin axis produces lateral
acceleration, which shows up as curvature in the image-plane track. This
module fits that curvature over the post-trigger window and reports a
directional proxy — which way the ball path bends and how strong the signal
is relative to track noise.

The quadratic coefficient is origin-invariant (shifting the time origin
changes the linear and constant terms but never the curvature), so the
proxy does not depend on the sound-trigger firing exactly at impact.

Contract (same as every camera signal): it informs, it never overrides.
The value is a proxy, not a calibrated spin-axis angle; it is persisted
beside the IWR horizontal value and gated on track quality.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from openflight.camera.ball_flight import CameraBallGeometry, _track_launch_ball
from openflight.camera.club_motion import ReferenceBall, detect_impact_reference_ball

MIN_TRACK_POINTS = 6
MIN_WINDOW_MS = 30.0
MAX_MEDIAN_RESIDUAL_PX = 1.5
# The fitted curvature must bend the path at least this much by the end of
# the track, so a "significant" curve is also a visible one.
MIN_END_DEVIATION_PX = 0.75
# |curvature| must exceed this multiple of the jackknife spread to count as
# a signal rather than track noise.
SIGNIFICANCE_FACTOR = 3.0


@dataclass(frozen=True)
class SpinAxisProxy:
    """Directional spin-axis proxy from post-launch path curvature."""

    status: str
    direction: str | None = None
    # Signed lateral acceleration in image space (px/s^2), target-right
    # positive after the capture's pixel-sign convention is applied.
    curvature_px_per_s2: float | None = None
    confidence_tier: str = "withheld"
    n_points: int = 0
    window_ms: float | None = None
    median_residual_px: float | None = None
    curvature_mad_px_per_s2: float | None = None


def _fit_curvature(times: np.ndarray, xs: np.ndarray) -> np.ndarray | None:
    """Quadratic-fit coefficients [c2, c1, c0], or None on a degenerate fit."""
    try:
        coeffs = np.polyfit(times, xs, 2)
    except (np.linalg.LinAlgError, ValueError):
        return None
    return coeffs if np.all(np.isfinite(coeffs)) else None


# The quality-gate pipeline is a series of early returns, one per gate, each
# carrying its own machine-readable reason code — the same shape as the
# horizontal estimator's gates.
# pylint: disable-next=too-many-return-statements,too-many-branches
def estimate_spin_axis_proxy(
    frames: np.ndarray,
    timestamps_ns: np.ndarray,
    *,
    trigger_ns: int,
    geometry: CameraBallGeometry,
    reference_ball: ReferenceBall | None = None,
) -> SpinAxisProxy:
    """Estimate the directional spin-axis proxy from post-launch curvature.

    Tracks the ball over the full post-trigger window (the horizontal
    estimator keeps its own, shorter, tuned window), fits a quadratic to the
    image-plane x(t), and gates the curvature on track quality. Declines
    always carry a machine-readable reason code.
    """
    if frames.ndim != 3 or len(frames) < 4 or len(timestamps_ns) != len(frames):
        return SpinAxisProxy("rejected_invalid_camera_frames")
    timestamps = np.asarray(timestamps_ns, dtype=np.int64)
    if timestamps.shape != (len(frames),):
        return SpinAxisProxy("rejected_invalid_camera_timing")

    trigger_frame = int(np.argmin(np.abs(timestamps - trigger_ns)))
    if trigger_frame >= len(frames) - 1:
        return SpinAxisProxy("rejected_no_post_trigger_frames")

    ball = reference_ball
    if ball is None:
        try:
            ball = detect_impact_reference_ball(frames, trigger_frame_index=trigger_frame)
        except ValueError:
            return SpinAxisProxy("withheld_reference_ball_not_found")
    if not 9.0 <= ball.diameter_px <= 30.0:
        return SpinAxisProxy("withheld_reference_ball_out_of_bounds")

    track = _track_launch_ball(
        frames,
        trigger_frame=trigger_frame,
        reference_ball=ball,
        window_frames=len(frames) - trigger_frame,
    )
    if len(track) < MIN_TRACK_POINTS:
        return SpinAxisProxy("withheld_insufficient_track", n_points=len(track))

    ordered = sorted(track.items())
    track_frames = np.asarray([frame for frame, _candidate in ordered], dtype=int)
    xs = np.asarray([candidate.x for _frame, candidate in ordered])
    trigger_ts = int(timestamps[trigger_frame])
    times = (timestamps[track_frames] - trigger_ts) / 1e9
    if np.any(times < 0.0):
        return SpinAxisProxy("withheld_insufficient_track", n_points=len(ordered))
    span_s = float(times[-1] - times[0])
    window_ms = span_s * 1000.0
    if span_s * 1000.0 < MIN_WINDOW_MS:
        return SpinAxisProxy("withheld_short_window", n_points=len(ordered), window_ms=window_ms)

    coeffs = _fit_curvature(times, xs)
    if coeffs is None:
        return SpinAxisProxy("withheld_fit_failed", n_points=len(ordered), window_ms=window_ms)
    residuals = np.abs(xs - np.polyval(coeffs, times))
    median_residual = float(np.median(residuals))
    if median_residual > MAX_MEDIAN_RESIDUAL_PX:
        return SpinAxisProxy(
            "withheld_high_residual",
            n_points=len(ordered),
            window_ms=window_ms,
            median_residual_px=median_residual,
        )

    jackknife = []
    for omitted in range(len(ordered)):
        keep = np.ones(len(ordered), dtype=bool)
        keep[omitted] = False
        candidate = _fit_curvature(times[keep], xs[keep])
        if candidate is not None:
            jackknife.append(float(candidate[0]))
    curvature = float(2.0 * coeffs[0])  # quadratic coefficient -> acceleration
    mad = (
        float(np.median(np.abs(np.asarray(jackknife) - np.median(jackknife))))
        if len(jackknife) == len(ordered)
        else float("inf")
    )
    signed = curvature * geometry.horizontal_pixel_sign
    end_deviation = abs(coeffs[0]) * span_s * span_s
    if end_deviation < MIN_END_DEVIATION_PX or abs(coeffs[0]) < SIGNIFICANCE_FACTOR * mad:
        return SpinAxisProxy(
            "withheld_curvature_not_significant",
            n_points=len(ordered),
            window_ms=window_ms,
            median_residual_px=median_residual,
            curvature_mad_px_per_s2=mad,
        )

    return SpinAxisProxy(
        "accepted_experimental",
        direction="right" if signed > 0.0 else "left",
        curvature_px_per_s2=signed,
        confidence_tier="experimental",
        n_points=len(ordered),
        window_ms=window_ms,
        median_residual_px=median_residual,
        curvature_mad_px_per_s2=mad,
    )
