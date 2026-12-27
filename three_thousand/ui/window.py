from __future__ import annotations

import os
import sys

import cv2
import numpy as np

WINDOW_TITLE = "3000"
WINDOW_WIDTH = 480
_CLOSE_KEYS = {ord("q"), ord("Q"), 27}  # 27 = Esc


def display_available() -> bool:
    """False on Linux without a display, where opening a window would abort the process."""
    if not sys.platform.startswith("linux"):
        return True
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


class LiveWindow:
    """Small, resizable, always-on-top window showing the live feed."""

    def __init__(self, title: str = WINDOW_TITLE, width: int = WINDOW_WIDTH) -> None:
        self._title = title
        self._width = width
        self._open = False

    def show(self, frame: np.ndarray, wait_ms: int = 1) -> bool:
        """Draw a frame. Returns False once the user closes the window (q, Esc or the X)."""
        if not self._open:
            height = round(self._width * frame.shape[0] / frame.shape[1])
            cv2.namedWindow(self._title, cv2.WINDOW_NORMAL | cv2.WINDOW_KEEPRATIO)
            cv2.resizeWindow(self._title, self._width, height)
            cv2.setWindowProperty(self._title, cv2.WND_PROP_TOPMOST, 1)
            self._open = True
        cv2.imshow(self._title, frame)
        key = cv2.waitKey(max(1, wait_ms))
        if key != -1 and (key & 0xFF) in _CLOSE_KEYS:
            return False
        return cv2.getWindowProperty(self._title, cv2.WND_PROP_VISIBLE) >= 1

    def close(self) -> None:
        if self._open:
            self._open = False
            try:
                cv2.destroyWindow(self._title)
            except cv2.error:
                pass  # already closed with the X
