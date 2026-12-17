from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np


def _utc_suffix() -> str:
    return datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


Source = int | str


def parse_source(value: str | int) -> Source:
    """Turn a CLI value into an OpenCV source: digits -> camera index, else a file path."""
    if isinstance(value, int):
        return value
    value = value.strip()
    return int(value) if value.isdigit() else value


def open_capture(source: Source = 0) -> cv2.VideoCapture:
    """Open a capture. On Windows, camera indexes try DirectShow first: the default
    Media Foundation backend can open a webcam yet fail to stream from it."""
    if sys.platform == "win32" and isinstance(source, int):
        try:
            capture = cv2.VideoCapture(source, cv2.CAP_DSHOW)
        except Exception:
            capture = None
        if capture is not None and capture.isOpened():
            return capture
        if capture is not None:
            capture.release()
    return cv2.VideoCapture(source)


def is_camera_available(camera_index: Source = 0) -> bool:
    try:
        capture = open_capture(camera_index)
    except Exception:
        return False

    try:
        if not capture or not capture.isOpened():
            return False
        ok, _ = capture.read()
        return bool(ok)
    except Exception:
        return False
    finally:
        if capture:
            capture.release()


def capture_frame(camera_index: Source = 0) -> np.ndarray | None:
    try:
        capture = open_capture(camera_index)
    except Exception:
        return None

    try:
        if not capture or not capture.isOpened():
            return None
        ok, frame = capture.read()
        if not ok:
            return None
        return frame
    except Exception:
        return None
    finally:
        if capture:
            capture.release()


def save_frame(frame: np.ndarray, snapshots_dir: Path) -> Path:
    snapshots_dir.mkdir(parents=True, exist_ok=True)
    snapshot_path = snapshots_dir / f"{_utc_suffix()}.jpg"
    if not cv2.imwrite(str(snapshot_path), frame):
        raise RuntimeError("Failed to write snapshot image to disk.")
    return snapshot_path
