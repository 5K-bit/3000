import cv2
import numpy as np
import pytest
from typer.testing import CliRunner

from three_thousand import cli
from three_thousand.core import camera

runner = CliRunner()


class FakeCamera:
    """Dark for the first 5 reads (warm-up), then bright."""

    def __init__(self):
        self.reads = 0

    def isOpened(self):
        return True

    def read(self):
        self.reads += 1
        value = 0 if self.reads <= 5 else 200
        return True, np.full((8, 8, 3), value, dtype=np.uint8)

    def release(self):
        pass


def test_capture_frame_discards_warmup_frames(monkeypatch) -> None:
    monkeypatch.setattr(camera, "open_capture", lambda _src: FakeCamera())
    frame = camera.capture_frame(0)
    assert frame is not None and frame.mean() == 200


def test_capture_frame_does_not_warm_up_video_files(monkeypatch) -> None:
    fake = FakeCamera()
    monkeypatch.setattr(camera, "open_capture", lambda _src: fake)
    camera.capture_frame("clip.avi")
    assert fake.reads == 1


def test_snapshot_warns_when_frame_is_nearly_black(monkeypatch) -> None:
    black = np.zeros((16, 16, 3), dtype=np.uint8)
    monkeypatch.setattr(cli, "capture_frame", lambda _idx: black)
    result = runner.invoke(cli.app, ["snapshot"])
    assert result.exit_code == 0
    assert "nearly black" in result.stdout


def test_snapshot_no_warning_for_normal_frame(monkeypatch) -> None:
    bright = np.full((16, 16, 3), 120, dtype=np.uint8)
    monkeypatch.setattr(cli, "capture_frame", lambda _idx: bright)
    result = runner.invoke(cli.app, ["snapshot"])
    assert result.exit_code == 0
    assert "nearly black" not in result.stdout


def test_watch_prints_summary_with_peak_motion(tmp_path) -> None:
    path = tmp_path / "still.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
    if not writer.isOpened():
        pytest.skip("no video writer available")
    for _ in range(12):
        writer.write(np.full((48, 64, 3), 90, dtype=np.uint8))
    writer.release()
    result = runner.invoke(cli.app, ["watch", "--source", str(path), "--interval-seconds", "0"])
    assert result.exit_code == 0, result.stdout
    assert "Processed 12 frames; peak motion 0.0000" in result.stdout
    assert "mean brightness 89/255" in result.stdout or "mean brightness 90/255" in result.stdout  # MJPEG is lossy


def test_watch_warns_when_camera_image_is_black(tmp_path) -> None:
    path = tmp_path / "black.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
    if not writer.isOpened():
        pytest.skip("no video writer available")
    for _ in range(12):
        writer.write(np.zeros((48, 64, 3), dtype=np.uint8))
    writer.release()
    result = runner.invoke(cli.app, ["watch", "--source", str(path), "--interval-seconds", "0"])
    assert result.exit_code == 0
    assert "nearly black" in result.stdout


def _fake_cv2_capture(monkeypatch, level, openable_index=0):
    class Cap:
        def __init__(self, index, backend=None):
            self.index = index

        def isOpened(self):
            return level is not None and self.index == openable_index

        def read(self):
            return True, np.full((12, 16, 3), level, dtype=np.uint8)

        def release(self):
            pass

    monkeypatch.setattr(cv2, "VideoCapture", Cap)


def test_diagnose_reports_best_picture(monkeypatch) -> None:
    _fake_cv2_capture(monkeypatch, 120)
    result = runner.invoke(cli.app, ["diagnose", "--max-index", "1", "--frames", "3"])
    assert result.exit_code == 0, result.stdout
    assert "Best picture: index 0" in result.stdout


def test_diagnose_flags_black_camera(monkeypatch) -> None:
    _fake_cv2_capture(monkeypatch, 0)
    result = runner.invoke(cli.app, ["diagnose", "--max-index", "1", "--frames", "3"])
    assert result.exit_code == 1
    assert "nearly black" in result.stdout


def test_diagnose_with_no_camera(monkeypatch) -> None:
    _fake_cv2_capture(monkeypatch, None)
    result = runner.invoke(cli.app, ["diagnose", "--max-index", "1", "--frames", "3"])
    assert result.exit_code == 1
    assert "No camera returned any frames" in result.stdout


def test_diagnose_compares_backends_on_windows(monkeypatch) -> None:
    from three_thousand.core import camera

    monkeypatch.setattr(camera.sys, "platform", "win32")
    _fake_cv2_capture(monkeypatch, 120)
    result = runner.invoke(cli.app, ["diagnose", "--max-index", "0", "--frames", "2"])
    assert result.exit_code == 0
    for name in ("default", "dshow", "msmf"):
        assert name in result.stdout
