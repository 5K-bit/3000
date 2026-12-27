import cv2
import numpy as np
import pytest
from typer.testing import CliRunner

from three_thousand import cli
from three_thousand.core.config import AppConfig
from three_thousand.ui import window as window_module

runner = CliRunner()


class FakeWindow:
    """Stands in for the real window; 'closes' after `close_after` frames."""

    def __init__(self, close_after=None):
        self.close_after = close_after
        self.shown = 0
        self.closed = False

    def show(self, frame, wait_ms=1):
        self.shown += 1
        return self.close_after is None or self.shown < self.close_after

    def close(self):
        self.closed = True


class FakeCamera:
    def __init__(self):
        self.released = False

    def isOpened(self):
        return True

    def read(self):
        return True, np.full((48, 64, 3), 120, dtype=np.uint8)

    def release(self):
        self.released = True


@pytest.fixture
def camera(monkeypatch):
    fake = FakeCamera()
    monkeypatch.setattr(cli, "open_capture", lambda _src: fake)
    return fake


def use_window(monkeypatch, fake):
    monkeypatch.setattr(cli, "LiveWindow", lambda: fake)
    monkeypatch.setattr(cli, "display_available", lambda: True, raising=False)
    return fake


def test_bare_command_opens_window_and_stops_when_it_closes(monkeypatch, camera) -> None:
    fake = use_window(monkeypatch, FakeWindow(close_after=4))
    result = runner.invoke(cli.app, [])
    assert result.exit_code == 0, result.output
    assert fake.shown == 4
    assert fake.closed and camera.released


def test_bare_command_honours_source_env(monkeypatch) -> None:
    seen = []
    monkeypatch.setenv("THREE_THOUSAND_SOURCE", "2")
    monkeypatch.setattr(cli, "open_capture", lambda src: seen.append(src) or FakeCamera())
    use_window(monkeypatch, FakeWindow(close_after=1))
    runner.invoke(cli.app, [])
    assert seen == [2]


def test_bare_command_supports_auto_source(monkeypatch) -> None:
    seen = []
    monkeypatch.setenv("THREE_THOUSAND_SOURCE", "auto")
    monkeypatch.setattr(cli, "find_best_camera", lambda: (1, 120.0))
    monkeypatch.setattr(cli, "open_capture", lambda src: seen.append(src) or FakeCamera())
    use_window(monkeypatch, FakeWindow(close_after=1))
    result = runner.invoke(cli.app, [])
    assert result.exit_code == 0, result.output
    assert seen == [1]


def test_watch_has_no_window_unless_asked(monkeypatch, camera) -> None:
    fake = use_window(monkeypatch, FakeWindow())
    assert runner.invoke(cli.app, ["watch", "--max-frames", "2", "--interval-seconds", "0"]).exit_code == 0
    assert fake.shown == 0
    result = runner.invoke(cli.app, ["watch", "--show", "--max-frames", "2", "--interval-seconds", "0"])
    assert result.exit_code == 0
    assert fake.shown == 2 and fake.closed


def test_window_is_smoother_than_motion_checks(monkeypatch, camera) -> None:
    """Every camera frame is shown, but motion is only checked once per interval."""
    fake = use_window(monkeypatch, FakeWindow(close_after=20))
    result = runner.invoke(cli.app, ["watch", "--show", "--interval-seconds", "60"])
    assert fake.shown == 20
    assert "Processed 1 frames" in result.output


@pytest.mark.parametrize(
    ("key", "visible", "expected"),
    [(-1, 1.0, True), (ord("q"), 1.0, False), (27, 1.0, False), (-1, 0.0, False)],
)
def test_live_window_closes_on_q_esc_or_x(monkeypatch, key, visible, expected) -> None:
    for name in ("namedWindow", "resizeWindow", "setWindowProperty", "imshow"):
        monkeypatch.setattr(cv2, name, lambda *a: None)
    monkeypatch.setattr(cv2, "waitKey", lambda _ms: key)
    monkeypatch.setattr(cv2, "getWindowProperty", lambda *a: visible)
    window = window_module.LiveWindow()
    assert window.show(np.zeros((48, 64, 3), dtype=np.uint8)) is expected


def test_data_dir_env_keeps_data_in_one_place(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("THREE_THOUSAND_DATA_DIR", str(tmp_path / "home"))
    assert AppConfig().data_dir == tmp_path / "home"
    monkeypatch.delenv("THREE_THOUSAND_DATA_DIR")
    assert str(AppConfig().data_dir) == "data"


def test_no_display_gives_a_clear_error_without_opening_the_camera(monkeypatch) -> None:
    """Without a display, OpenCV's window toolkit aborts the whole process."""
    opened = []
    monkeypatch.setattr(window_module.sys, "platform", "linux")
    for name in ("DISPLAY", "WAYLAND_DISPLAY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(cli, "open_capture", lambda src: opened.append(src) or FakeCamera())
    monkeypatch.setattr(cli, "LiveWindow", lambda: FakeWindow(close_after=1))
    result = runner.invoke(cli.app, [])
    assert result.exit_code == 1
    assert "No display" in result.output
    assert opened == []


@pytest.mark.parametrize(
    ("platform", "env", "expected"),
    [("win32", {}, True), ("darwin", {}, True), ("linux", {}, False),
     ("linux", {"DISPLAY": ":0"}, True), ("linux", {"WAYLAND_DISPLAY": "wayland-0"}, True)],
)
def test_display_available(monkeypatch, platform, env, expected) -> None:
    monkeypatch.setattr(window_module.sys, "platform", platform)
    for name in ("DISPLAY", "WAYLAND_DISPLAY"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    assert window_module.display_available() is expected
