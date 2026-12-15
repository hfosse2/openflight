"""Tests for the experimental spin-axis proxy (post-launch curvature)."""

import numpy as np
import pytest

import openflight.camera.spin_axis as spin_axis_module
from openflight.camera.ball_flight import BallCandidate, CameraBallGeometry
from openflight.camera.club_motion import ReferenceBall
from openflight.camera.spin_axis import estimate_spin_axis_proxy

FPS = 300.0
INTERVAL_NS = int(1e9 / FPS)  # ~3.33 ms per frame
TRIGGER_FRAME = 10
N_FRAMES = 50  # 40 post-trigger frames ≈ 133 ms


def geometry(pixel_sign: float = 1.0) -> CameraBallGeometry:
    return CameraBallGeometry(
        camera_height_m=0.2032,
        radar_height_m=0.1524,
        tee_range_m=1.524,
        ball_height_m=0.04,
        horizontal_pixel_sign=pixel_sign,
        image_width_px=320,
        image_height_px=200,
    )


def frames_and_timing(n_frames: int = N_FRAMES):
    frames = np.zeros((n_frames, 200, 320), dtype=np.uint8)
    timestamps = np.arange(n_frames, dtype=np.int64) * INTERVAL_NS
    trigger_ns = int(timestamps[TRIGGER_FRAME])
    return frames, timestamps, trigger_ns


def reference_ball(diameter_px: float = 14.0) -> ReferenceBall:
    return ReferenceBall(x=160.0, y=100.0, diameter_px=diameter_px, area_px=140)


def install_track(monkeypatch, x_of_frame):
    """Replace the shared tracker with a synthetic frame→x map."""
    track = {
        frame: BallCandidate(
            x=x_of_frame(frame),
            y=100.0 - 2.0 * (frame - TRIGGER_FRAME),
            area=120,
            width=12,
            height=12,
            fill=0.9,
            circularity=0.9,
            mean_intensity=250.0,
        )
        for frame in range(TRIGGER_FRAME, N_FRAMES)
    }
    monkeypatch.setattr(spin_axis_module, "_track_launch_ball", lambda *_a, **_k: track)
    return track


def quadratic_x(acceleration_px_s2: float, velocity_px_s: float = 50.0, x0: float = 100.0):
    """x(t) = x0 + v·t + ½·a·t², t in seconds after the trigger frame."""

    def x_of_frame(frame: int) -> float:
        t = (frame - TRIGGER_FRAME) * INTERVAL_NS / 1e9
        return x0 + velocity_px_s * t + 0.5 * acceleration_px_s2 * t * t

    return x_of_frame


class TestSpinAxisProxy:
    def test_recovers_curvature_direction_and_magnitude(self, monkeypatch):
        install_track(monkeypatch, quadratic_x(200.0))
        frames, timestamps, trigger_ns = frames_and_timing()

        result = estimate_spin_axis_proxy(
            frames,
            timestamps,
            trigger_ns=trigger_ns,
            geometry=geometry(),
            reference_ball=reference_ball(),
        )

        assert result.status == "accepted_experimental"
        assert result.confidence_tier == "experimental"
        assert result.direction == "right"
        assert result.curvature_px_per_s2 == pytest.approx(200.0, rel=0.05)
        assert result.n_points == N_FRAMES - TRIGGER_FRAME
        assert result.window_ms == pytest.approx(130.0, rel=0.02)

    def test_leftward_curve_is_direction_left(self, monkeypatch):
        install_track(monkeypatch, quadratic_x(-200.0))
        frames, timestamps, trigger_ns = frames_and_timing()

        result = estimate_spin_axis_proxy(
            frames,
            timestamps,
            trigger_ns=trigger_ns,
            geometry=geometry(),
            reference_ball=reference_ball(),
        )

        assert result.status == "accepted_experimental"
        assert result.direction == "left"
        assert result.curvature_px_per_s2 == pytest.approx(-200.0, rel=0.05)

    def test_mirrored_capture_flips_the_physical_direction(self, monkeypatch):
        # A mirrored preview stores the flip, so the same stored curvature
        # maps to the opposite physical direction.
        install_track(monkeypatch, quadratic_x(200.0))
        frames, timestamps, trigger_ns = frames_and_timing()

        result = estimate_spin_axis_proxy(
            frames,
            timestamps,
            trigger_ns=trigger_ns,
            geometry=geometry(pixel_sign=-1.0),
            reference_ball=reference_ball(),
        )

        assert result.status == "accepted_experimental"
        assert result.direction == "left"
        assert result.curvature_px_per_s2 == pytest.approx(-200.0, rel=0.05)

    def test_straight_track_is_withheld_not_accepted(self, monkeypatch):
        install_track(monkeypatch, quadratic_x(0.0))
        frames, timestamps, trigger_ns = frames_and_timing()

        result = estimate_spin_axis_proxy(
            frames,
            timestamps,
            trigger_ns=trigger_ns,
            geometry=geometry(),
            reference_ball=reference_ball(),
        )

        assert result.status == "withheld_curvature_not_significant"
        assert result.direction is None
        assert result.confidence_tier == "withheld"

    def test_insufficient_track_is_withheld(self, monkeypatch):
        def x_of_frame(frame):
            return 100.0 + 50.0 * (frame - TRIGGER_FRAME) * INTERVAL_NS / 1e9

        track = {
            frame: BallCandidate(
                x=x_of_frame(frame),
                y=100.0,
                area=120,
                width=12,
                height=12,
                fill=0.9,
                circularity=0.9,
                mean_intensity=250.0,
            )
            for frame in range(TRIGGER_FRAME, TRIGGER_FRAME + 5)
        }
        monkeypatch.setattr(spin_axis_module, "_track_launch_ball", lambda *_a, **_k: track)
        frames, timestamps, trigger_ns = frames_and_timing()

        result = estimate_spin_axis_proxy(
            frames,
            timestamps,
            trigger_ns=trigger_ns,
            geometry=geometry(),
            reference_ball=reference_ball(),
        )

        assert result.status == "withheld_insufficient_track"
        assert result.n_points == 5

    def test_short_window_is_withheld(self, monkeypatch):
        def x_of_frame(frame):
            t = (frame - TRIGGER_FRAME) * INTERVAL_NS / 1e9
            return 100.0 + 50.0 * t + 100.0 * t * t

        # 9 frames span ~27 ms, below the 30 ms identifiability floor.
        track = {
            frame: BallCandidate(
                x=x_of_frame(frame),
                y=100.0,
                area=120,
                width=12,
                height=12,
                fill=0.9,
                circularity=0.9,
                mean_intensity=250.0,
            )
            for frame in range(TRIGGER_FRAME, TRIGGER_FRAME + 9)
        }
        monkeypatch.setattr(spin_axis_module, "_track_launch_ball", lambda *_a, **_k: track)
        frames, timestamps, trigger_ns = frames_and_timing()

        result = estimate_spin_axis_proxy(
            frames,
            timestamps,
            trigger_ns=trigger_ns,
            geometry=geometry(),
            reference_ball=reference_ball(),
        )

        assert result.status == "withheld_short_window"
        assert result.window_ms < 30.0

    def test_noisy_track_is_withheld_on_residual(self, monkeypatch):
        rng = np.random.default_rng(7)

        def x_of_frame(frame):
            return quadratic_x(200.0)(frame) + rng.normal(0.0, 3.0)

        install_track(monkeypatch, x_of_frame)
        frames, timestamps, trigger_ns = frames_and_timing()

        result = estimate_spin_axis_proxy(
            frames,
            timestamps,
            trigger_ns=trigger_ns,
            geometry=geometry(),
            reference_ball=reference_ball(),
        )

        assert result.status == "withheld_high_residual"
        assert result.median_residual_px > 1.5

    def test_reference_ball_out_of_bounds_is_withheld(self, monkeypatch):
        install_track(monkeypatch, quadratic_x(200.0))
        frames, timestamps, trigger_ns = frames_and_timing()

        result = estimate_spin_axis_proxy(
            frames,
            timestamps,
            trigger_ns=trigger_ns,
            geometry=geometry(),
            reference_ball=reference_ball(diameter_px=5.0),
        )

        assert result.status == "withheld_reference_ball_out_of_bounds"

    def test_missing_reference_ball_is_withheld(self, monkeypatch):
        install_track(monkeypatch, quadratic_x(200.0))

        def boom(_frames, *, trigger_frame_index):
            raise ValueError("no ball")

        monkeypatch.setattr(spin_axis_module, "detect_impact_reference_ball", boom)
        frames, timestamps, trigger_ns = frames_and_timing()

        result = estimate_spin_axis_proxy(
            frames, timestamps, trigger_ns=trigger_ns, geometry=geometry(), reference_ball=None
        )

        assert result.status == "withheld_reference_ball_not_found"

    def test_invalid_frames_are_rejected(self, monkeypatch):
        install_track(monkeypatch, quadratic_x(200.0))
        frames, timestamps, trigger_ns = frames_and_timing()

        result = estimate_spin_axis_proxy(
            frames[:2],
            timestamps,
            trigger_ns=trigger_ns,
            geometry=geometry(),
            reference_ball=reference_ball(),
        )

        assert result.status == "rejected_invalid_camera_frames"

    def test_trigger_on_last_frame_is_rejected(self, monkeypatch):
        install_track(monkeypatch, quadratic_x(200.0))
        frames, timestamps, _ = frames_and_timing()

        result = estimate_spin_axis_proxy(
            frames,
            timestamps,
            trigger_ns=int(timestamps[-1]),
            geometry=geometry(),
            reference_ball=reference_ball(),
        )

        assert result.status == "rejected_no_post_trigger_frames"


class TestTrackWindowParameter:
    """The shared tracker keeps the horizontal estimator's tuned window."""

    def _scan_length(self, monkeypatch, **kwargs):
        from openflight.camera import ball_flight as ball_flight_module

        captured = {}

        def fake_pixel_paths(nodes, anchor):
            captured["nodes"] = nodes
            return [[]]

        monkeypatch.setattr(ball_flight_module, "_candidates", lambda *_a, **_k: [])
        monkeypatch.setattr(ball_flight_module, "_pixel_paths", fake_pixel_paths)
        frames = np.zeros((45, 200, 320), dtype=np.uint8)

        ball_flight_module._track_launch_ball(
            frames, trigger_frame=10, reference_ball=reference_ball(), **kwargs
        )

        return len(captured["nodes"])

    def test_default_window_is_the_tuned_fifteen_frames(self, monkeypatch):
        assert self._scan_length(monkeypatch) == 15

    def test_explicit_window_extends_the_scan(self, monkeypatch):
        assert self._scan_length(monkeypatch, window_frames=35) == 35

    def test_window_beyond_the_capture_clamps(self, monkeypatch):
        assert self._scan_length(monkeypatch, window_frames=1000) == 35
