from __future__ import annotations

import sys
from collections.abc import Callable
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


def backend_candidates() -> list[tuple[str, int | None]]:
    """Capture backends worth comparing on this OS (None = OpenCV's default choice)."""
    candidates: list[tuple[str, int | None]] = [("default", None)]
    if sys.platform == "win32":
        for name, attr in (("dshow", "CAP_DSHOW"), ("msmf", "CAP_MSMF")):
            if hasattr(cv2, attr):
                candidates.append((name, getattr(cv2, attr)))
    return candidates


def probe_camera(index: int, backend: int | None, frames: int = 30) -> dict:
    """Open one camera with one backend, read a burst of frames and report what came back."""
    return _probe(lambda: cv2.VideoCapture(index) if backend is None else cv2.VideoCapture(index, backend), frames)


def find_best_camera(max_index: int = 3, frames: int = 15) -> tuple[int, float] | None:
    """Return (index, brightness) of the brightest camera that delivers frames, or None.

    Cameras are opened the same way `watch` and `snapshot` open them, one at a time.
    The lowest index wins a tie.
    """
    best: tuple[int, float] | None = None
    for index in range(max_index + 1):
        brightness = _probe(lambda: open_capture(index), frames)["brightness"]
        if brightness is not None and (best is None or brightness > best[1]):
            best = (index, brightness)
    return best


def _probe(opener: Callable[[], cv2.VideoCapture], frames: int) -> dict:
    result = {"opened": False, "frames_ok": 0, "brightness": None, "size": None}
    try:
        capture = opener()
    except Exception:
        return result
    try:
        if not capture or not capture.isOpened():
            return result
        result["opened"] = True
        last = None
        for _ in range(frames):
            ok, frame = capture.read()
            if ok and frame is not None:
                result["frames_ok"] += 1
                last = frame
        if last is not None:
            result["brightness"] = round(mean_brightness(last), 1)
            result["size"] = f"{last.shape[1]}x{last.shape[0]}"
    except Exception:
        pass
    finally:
        if capture:
            capture.release()
    return result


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


WARMUP_FRAMES = 5
DARK_BRIGHTNESS = 15.0  # mean pixel value (0-255) below which a frame is considered nearly black


def mean_brightness(frame: np.ndarray) -> float:
    return float(frame.mean())


def discard_warmup(capture, count: int) -> None:
    """Webcams often return dark or half-exposed frames right after opening."""
    for _ in range(max(0, count)):
        capture.read()


def capture_frame(camera_index: Source = 0, warmup_frames: int = WARMUP_FRAMES) -> np.ndarray | None:
    try:
        capture = open_capture(camera_index)
    except Exception:
        return None

    try:
        if not capture or not capture.isOpened():
            return None
        if isinstance(camera_index, int):
            discard_warmup(capture, warmup_frames)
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
