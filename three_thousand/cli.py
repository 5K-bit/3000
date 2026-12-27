from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import asdict
from typing import Optional

import typer
from rich.table import Table

from three_thousand.core.camera import (
    DARK_BRIGHTNESS,
    WARMUP_FRAMES,
    backend_candidates,
    capture_frame,
    discard_warmup,
    find_best_camera,
    is_camera_available,
    mean_brightness,
    open_capture,
    parse_source,
    probe_camera,
    save_frame,
)
from three_thousand.core.config import AppConfig
from three_thousand.core.motion import MotionDetector
from three_thousand.obeos_events import (
    enqueue_event as publish_event,
    delivery_status,
    peek_delivery,
    publish_event as publish_event_sync,
    shutdown_delivery,
    start_delivery,
)
from three_thousand.storage.sqlite_store import SQLiteStore
from three_thousand.ui.console import console, print_error, print_events, print_motion_alert, print_snapshot_saved, print_status
from three_thousand.ui.window import LiveWindow, display_available

app = typer.Typer(help="3000 local-first camera sentinel. Run with no command to watch with a live window.")

SourceOption = typer.Option(
    "0",
    "--source",
    "-s",
    envvar="THREE_THOUSAND_SOURCE",
    help="Camera index (e.g. 0), 'auto' for the brightest working camera, or path to a video file.",
)


def _silence_opencv() -> None:
    """Scanning indexes that do not exist makes OpenCV log pages of expected errors."""
    try:
        import cv2

        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_SILENT)
    except Exception:
        pass


def _resolve_source(source: str) -> int | str:
    """Turn the --source value into a camera index or file path, scanning cameras for 'auto'."""
    if source.strip().lower() != "auto":
        return parse_source(source)
    _silence_opencv()
    best = find_best_camera()
    if best is None:
        print_error("No working camera found. Run '3000 diagnose' for details.")
        raise typer.Exit(code=1)
    index, brightness = best
    console.print(f"[cyan]Auto-selected camera {index} (brightness {brightness}/255).[/cyan]")
    return index


def _build_runtime(source: str = "0") -> tuple[AppConfig, SQLiteStore]:
    config = AppConfig(camera_index=_resolve_source(source))
    config.ensure_paths()
    store = SQLiteStore(config.database_path)
    store.initialize()
    return config, store


@app.callback(invoke_without_command=True)
def main(ctx: typer.Context) -> None:
    if ctx.invoked_subcommand is None:
        _run_watch(source=os.environ.get("THREE_THOUSAND_SOURCE") or "0", show=True)


@app.command()
def status(source: str = SourceOption) -> None:
    """Check whether the configured camera is available (exit 1 if not)."""
    config, _ = _build_runtime(source)
    try:
        available = is_camera_available(config.camera_index)
    except Exception:
        available = False
    print_status(available)
    console.print({"event_delivery": delivery_status()})
    if not available:
        raise typer.Exit(code=1)


@app.command()
def health(as_json: bool = typer.Option(False, "--json", help="Emit the report as JSON.")) -> None:
    """Fast health check that never touches the camera (exit 1 if unhealthy).

    Healthy means the local event store works and the OBEOS delivery queue, if
    configured, can be read. An unreachable OBEOS is not unhealthy: 3000 is local-first.
    """
    report: dict = {"store": "ok"}
    try:
        config = AppConfig()
        config.ensure_paths()
        SQLiteStore(config.database_path).initialize()
        report["data_dir"] = str(config.data_dir.resolve())
    except Exception as exc:
        report["store"] = f"error: {type(exc).__name__}"
    report["event_delivery"] = peek_delivery()
    healthy = report["store"] == "ok" and report["event_delivery"]["state"] != "offline"
    report["healthy"] = healthy
    if as_json:
        typer.echo(json.dumps(report))
    else:
        console.print(("[green]Healthy.[/green]" if healthy else "[red]Unhealthy.[/red]"))
        console.print(report)
    if not healthy:
        raise typer.Exit(code=1)


@app.command()
def diagnose(
    max_index: int = typer.Option(3, "--max-index", min=0, max=10, help="Highest camera index to try."),
    frames: int = typer.Option(30, "--frames", min=1, max=300, help="Frames to read per camera/backend."),
) -> None:
    """Try every camera index and capture backend and report what each one returns.

    Use this when a camera is 'available' but the picture is black or motion is never seen.
    """
    _silence_opencv()
    table = Table(title="Camera diagnosis")
    for column in ("Index", "Backend", "Opened", "Frames", "Size", "Brightness"):
        table.add_column(column)
    best = None
    for index in range(max_index + 1):
        for name, backend in backend_candidates():
            r = probe_camera(index, backend, frames)
            table.add_row(
                str(index), name, "yes" if r["opened"] else "no", f"{r['frames_ok']}/{frames}",
                r["size"] or "-", "-" if r["brightness"] is None else f"{r['brightness']}/255",
            )
            if r["brightness"] is not None and (best is None or r["brightness"] > best[2]):
                best = (index, name, r["brightness"])
    console.print(table)
    if best is None:
        print_error("No camera returned any frames.")
        raise typer.Exit(code=1)
    if best[2] < DARK_BRIGHTNESS:
        print_error(
            "Every camera returned a nearly black image. It is not the backend: check for a lens cover, "
            "privacy shutter or keyboard camera switch, add light, and confirm the Windows Camera app shows a picture."
        )
        raise typer.Exit(code=1)
    console.print(f"[green]Best picture: index {best[0]}, backend {best[1]}, brightness {best[2]}/255.[/green]")


@app.command("publish-test")
def publish_test(
    url: Optional[str] = typer.Option(
        None, "--url", envvar="OBEOS_EVENT_URL", help="OBEOS Event API publish endpoint."
    ),
) -> None:
    """Send one clearly-synthetic event to OBEOS and report whether it was accepted.

    Needs no camera. Exit 0 only if OBEOS answered with a 2xx status.
    """
    if not url or not url.strip():
        print_error("No endpoint. Set OBEOS_EVENT_URL or pass --url (e.g. http://127.0.0.1:8000/events/v1/publish).")
        raise typer.Exit(code=1)
    event_id = str(uuid.uuid4())
    payload = {"synthetic": True, "camera_id": "synthetic", "note": "3000 publish-test; not a real detection"}
    if publish_event_sync("project3000.selftest.published", payload, endpoint=url, event_id=event_id):
        console.print(f"[green]Accepted by OBEOS.[/green] event_id={event_id}")
        return
    print_error(f"OBEOS did not accept the event (event_id={event_id}). Is the Event API running at {url}?")
    raise typer.Exit(code=1)


@app.command()
def snapshot(source: str = SourceOption) -> None:
    """Capture and store a single camera frame."""
    config, store = _build_runtime(source)
    try:
        frame = capture_frame(config.camera_index)
        if frame is None:
            print_error("Unable to capture frame. Is a camera available?")
            raise typer.Exit(code=1)
        snapshot_path = save_frame(frame, config.snapshots_dir)
        brightness = mean_brightness(frame)
        store.add_event(
            event_type="snapshot_created",
            confidence=1.0,
            snapshot_path=str(snapshot_path),
            metadata={"brightness": round(brightness, 1)},
        )
        publish_event("project3000.snapshot.created", {"snapshot_path": str(snapshot_path)})
        print_snapshot_saved(str(snapshot_path))
        if brightness < DARK_BRIGHTNESS:
            console.print(
                f"[yellow]Warning: the frame is nearly black (brightness {brightness:.1f}/255). "
                "Check for a lens cover or privacy shutter, low light, or another app holding the camera.[/yellow]"
            )
    except typer.Exit:
        raise
    except RuntimeError as exc:
        print_error(str(exc))
        raise typer.Exit(code=1) from exc
    except Exception:
        print_error("Snapshot failed unexpectedly.")
        raise typer.Exit(code=1)


@app.command()
def watch(
    source: str = SourceOption,
    interval_seconds: float = typer.Option(0.2, "--interval-seconds", min=0.0),
    motion_threshold: float = typer.Option(0.02, "--motion-threshold", min=0.0, max=1.0),
    cooldown_seconds: float = typer.Option(
        5.0, "--cooldown-seconds", min=0.0, help="Minimum seconds between recorded motion events."
    ),
    max_frames: Optional[int] = typer.Option(None, "--max-frames", min=1, help="Stop after N frames."),
    warmup_frames: int = typer.Option(
        WARMUP_FRAMES, "--warmup-frames", min=0, help="Camera frames to discard first (ignored for video files)."
    ),
    show: bool = typer.Option(False, "--show", help="Show the live feed in a small window."),
) -> None:
    """Run motion detection loop and persist local events."""
    _run_watch(source, interval_seconds, motion_threshold, cooldown_seconds, max_frames, warmup_frames, show)


def _run_watch(
    source: str,
    interval_seconds: float = 0.2,
    motion_threshold: float = 0.02,
    cooldown_seconds: float = 5.0,
    max_frames: int | None = None,
    warmup_frames: int = WARMUP_FRAMES,
    show: bool = False,
) -> None:
    if show and not display_available():
        print_error("No display to open a window on. Use '3000 watch' without --show, or see '3000 --help'.")
        raise typer.Exit(code=1)
    config, store = _build_runtime(source)
    is_file = isinstance(config.camera_index, str)
    detector = MotionDetector(area_threshold_ratio=motion_threshold)
    try:
        capture = open_capture(config.camera_index)
    except Exception:
        print_error("OpenCV could not initialize camera capture.")
        raise typer.Exit(code=1)
    if not capture or not capture.isOpened():
        if capture:
            capture.release()
        print_error("Camera unavailable. Cannot start watch.")
        raise typer.Exit(code=1)
    start_delivery()
    window = LiveWindow() if show else None
    if window:
        console.print("[cyan]Watching camera feed. Press q in the window (or close it) to stop.[/cyan]")
    else:
        console.print("[cyan]Watching camera feed. Press Ctrl+C to stop.[/cyan]")
    last_checked_at: float | None = None
    last_event_at: float | None = None
    frames = 0
    peak_motion = 0.0
    brightness_total = 0.0
    if not is_file:
        discard_warmup(capture, warmup_frames)
    try:
        while max_frames is None or frames < max_frames:
            ok, frame = capture.read()
            if not ok:
                if is_file:
                    console.print("[cyan]End of video file.[/cyan]")
                else:
                    print_error("Camera frame read failed. Stopping watch.")
                break
            if window:
                if not window.show(frame, wait_ms=int(interval_seconds * 1000) if is_file else 1):
                    console.print("[cyan]Window closed.[/cyan]")
                    break
                # Show every camera frame, but check for motion only once per interval.
                now = time.monotonic()
                if not is_file and last_checked_at is not None and now - last_checked_at < interval_seconds:
                    continue
                last_checked_at = now
            frames += 1
            brightness_total += mean_brightness(frame)
            try:
                result = detector.detect(frame)
                peak_motion = max(peak_motion, result.confidence)
                now = time.monotonic()
                in_cooldown = last_event_at is not None and now - last_event_at < cooldown_seconds
                if result.detected and not in_cooldown:
                    last_event_at = now
                    snapshot_path = save_frame(frame, config.snapshots_dir)
                    store.add_event(
                        event_type="motion_detected",
                        confidence=result.confidence,
                        snapshot_path=str(snapshot_path),
                        metadata=result.metadata,
                    )
                    publish_event("project3000.motion.detected", {
                        "camera_id": str(config.camera_index),
                        "confidence": result.confidence,
                        "snapshot_path": str(snapshot_path),
                        "metadata": result.metadata,
                    })
                    print_motion_alert(result.confidence, str(snapshot_path))
            except Exception:
                print_error("Frame processing failed; continuing watch loop.")
            if not window:
                time.sleep(interval_seconds)
    except KeyboardInterrupt:
        console.print("[cyan]Watch stopped.[/cyan]")
    except Exception:
        print_error("Watch failed unexpectedly.")
        raise typer.Exit(code=1)
    finally:
        capture.release()
        if window:
            window.close()
        shutdown_delivery()
        if frames:
            console.print(
                f"Processed {frames} frames; peak motion {peak_motion:.4f} "
                f"(threshold {motion_threshold:.4f}); mean brightness {brightness_total / frames:.0f}/255.",
                markup=False,
                highlight=False,
                soft_wrap=True,
            )
            if brightness_total / frames < DARK_BRIGHTNESS:
                console.print(
                    "[yellow]The camera image is nearly black, so motion cannot be detected. Check for a lens "
                    "cover or privacy shutter, add light, or make sure this is the right camera (--source).[/yellow]"
                )


@app.command()
def events(
    limit: int = typer.Option(20, "--limit", min=1, max=1000),
    as_json: bool = typer.Option(False, "--json", help="Emit events as JSON lines."),
) -> None:
    """List recent motion events."""
    _, store = _build_runtime()
    found = store.list_events(limit=limit)
    if as_json:
        for event in found:
            typer.echo(json.dumps(asdict(event)))
        return
    print_events(found)


if __name__ == "__main__":
    app()
