import cv2
import numpy as np
import pytest
from typer.testing import CliRunner

from three_thousand import cli
from three_thousand.core import camera

runner = CliRunner()


@pytest.fixture
def fake_cameras(monkeypatch):
    """Install fake cameras: {index: brightness}, None = opens but never delivers a frame.

    Returns the list of (index, event) opens/releases so tests can check for leaks.
    """
    log: list[tuple[object, str]] = []

    def install(levels):
        class Cap:
            def __init__(self, index, backend=None):
                self.index = index
                if self.isOpened():
                    log.append((index, "open"))

            def isOpened(self):
                return self.index in levels

            def read(self):
                level = levels.get(self.index)
                if level is None:
                    return False, None
                return True, np.full((12, 16, 3), level, dtype=np.uint8)

            def release(self):
                if self.isOpened():
                    log.append((self.index, "release"))

        monkeypatch.setattr(cv2, "VideoCapture", Cap)
        return log

    return install


def test_auto_picks_brightest_camera(fake_cameras) -> None:
    fake_cameras({0: 3, 1: 120, 2: 60})
    assert camera.find_best_camera() == (1, 120.0)


def test_auto_skips_camera_that_opens_but_gives_no_frames(fake_cameras) -> None:
    fake_cameras({0: None, 2: 40})
    assert camera.find_best_camera() == (2, 40.0)


def test_auto_prefers_lowest_index_on_a_tie(fake_cameras) -> None:
    fake_cameras({1: 80, 2: 80})
    assert camera.find_best_camera() == (1, 80.0)


def test_auto_returns_none_without_a_working_camera(fake_cameras) -> None:
    fake_cameras({0: None})
    assert camera.find_best_camera() is None


def test_auto_releases_every_camera_it_opens(fake_cameras) -> None:
    log = fake_cameras({0: None, 1: 120})
    camera.find_best_camera()
    assert log == [(0, "open"), (0, "release"), (1, "open"), (1, "release")]


@pytest.mark.parametrize("value", ["auto", "AUTO", " auto "])
def test_snapshot_uses_the_auto_selected_camera(fake_cameras, value) -> None:
    fake_cameras({0: 0, 1: 120})
    result = runner.invoke(cli.app, ["snapshot", "--source", value])
    assert result.exit_code == 0, result.stdout
    assert "camera 1" in result.stdout
    assert "nearly black" not in result.stdout


def test_watch_uses_the_auto_selected_camera(fake_cameras) -> None:
    fake_cameras({0: 0, 1: 120})
    result = runner.invoke(
        cli.app, ["watch", "--max-frames", "3", "--interval-seconds", "0"], env={"THREE_THOUSAND_SOURCE": "auto"}
    )
    assert result.exit_code == 0, result.stdout
    assert "mean brightness 120/255" in result.stdout


def test_auto_still_warns_when_every_camera_is_black(fake_cameras) -> None:
    fake_cameras({0: 0, 1: 1})
    result = runner.invoke(cli.app, ["snapshot", "--source", "auto"])
    assert result.exit_code == 0
    assert "camera 1" in result.stdout
    assert "nearly black" in result.stdout


@pytest.mark.parametrize("command", ["status", "snapshot", "watch"])
def test_auto_fails_cleanly_without_a_camera(fake_cameras, command) -> None:
    fake_cameras({})
    result = runner.invoke(cli.app, [command, "--source", "auto"])
    assert result.exit_code == 1
    assert "No working camera found" in result.stdout


def test_default_source_does_not_scan_cameras(fake_cameras) -> None:
    log = fake_cameras({0: 50, 1: 120})
    result = runner.invoke(cli.app, ["snapshot"])
    assert result.exit_code == 0
    assert {index for index, _ in log} == {0}
