import numpy as np

from three_thousand.core import camera


class FakeCapture:
    def __init__(self, opened: bool, frame_ok: bool = True) -> None:
        self._opened = opened
        self._frame_ok = frame_ok
        self.released = False

    def isOpened(self) -> bool:  # noqa: N802
        return self._opened

    def read(self):
        if not self._frame_ok:
            return False, None
        return True, np.zeros((10, 10, 3), dtype=np.uint8)

    def release(self) -> None:
        self.released = True


def test_camera_availability_uses_capture(monkeypatch) -> None:
    monkeypatch.setattr(camera.cv2, "VideoCapture", lambda _idx: FakeCapture(opened=True))
    assert camera.is_camera_available(0) is True


def test_capture_frame_returns_none_when_unavailable(monkeypatch) -> None:
    monkeypatch.setattr(camera.cv2, "VideoCapture", lambda _idx: FakeCapture(opened=False))
    assert camera.capture_frame(0) is None


def test_open_capture_prefers_dshow_for_camera_index_on_windows(monkeypatch) -> None:
    import cv2
    from three_thousand.core import camera

    calls = []

    class Fake:
        def isOpened(self):
            return True

        def release(self):
            pass

    monkeypatch.setattr(camera.sys, "platform", "win32")
    monkeypatch.setattr(cv2, "VideoCapture", lambda *a: calls.append(a) or Fake())
    camera.open_capture(0)
    assert calls == [(0, cv2.CAP_DSHOW)]
    calls.clear()
    camera.open_capture("clip.avi")
    assert calls == [("clip.avi",)]
