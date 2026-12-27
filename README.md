# 3000

[![CI](https://github.com/5K-bit/3000/actions/workflows/ci.yml/badge.svg)](https://github.com/5K-bit/3000/actions/workflows/ci.yml)

3000 is a local-first computer vision sentinel. It watches a camera feed, detects motion, saves snapshots, and writes events locally.

## Requirements

- Python 3.11+
- OpenCV-compatible camera source

## Install

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Commands

```bash
3000            # live video in a small window, with motion detection
3000 status
3000 snapshot
3000 watch
3000 events
```

> **Windows, from any folder:** run `powershell -ExecutionPolicy Bypass -File scripts\install-command.ps1` once, then open a new terminal and type `3000`. It puts the launcher in `~\bin`, sets `THREE_THOUSAND_DATA_DIR` to this repo's `data` folder, and adds a small block to your PowerShell profile.
> **PowerShell without that step:** a bare `3000` is parsed as a number. Run `& 3000 status`, or `python -m three_thousand.cli status`. This also applies inside PowerShell scripts.
> On Windows, camera indexes use the DirectShow backend (falling back to the default), because Media Foundation can open a webcam but fail to stream.

### Command behavior

All camera commands take `--source` (or `THREE_THOUSAND_SOURCE`): a camera index like `0` (default), `auto`, or a path to a video file, so you can try 3000 without a webcam.

`--source auto` briefly opens camera indexes 0 to 3 and uses the one with the brightest picture, which skips cameras that are black or give no frames (often an infrared Windows Hello camera). It is a brightness check only, so it can pick the wrong camera when several work; set the index explicitly for unattended use.

- `3000`: same as `3000 watch --show`. Press `q` or Esc in the window, or close it, to stop. Set `THREE_THOUSAND_SOURCE` to use another camera.
- `3000 status`: checks the source; exits `1` if unavailable (usable as a health check).
- `3000 snapshot`: captures one frame, writes it to `data/snapshots/`, and records a `snapshot_created` event.
- `3000 watch`: frame-differencing motion detection. On motion:
  - saves snapshot
  - writes event to SQLite (`data/events.sqlite3`)
  - prints a Rich alert in terminal

  Options: `--motion-threshold` (area ratio, default 0.02), `--cooldown-seconds` (min gap between events, default 5), `--interval-seconds`, `--max-frames`, `--warmup-frames` (camera frames to discard first, default 5), `--show` (live window). On exit it prints frames processed, peak motion versus the threshold, and mean brightness, which tells you whether the camera is seeing change at all. A video file source stops at end of file.
- `3000 health`: fast check that never opens the camera. Healthy = local event store works and the OBEOS delivery queue (if configured) is readable. An unreachable OBEOS is *not* unhealthy (local-first). Exit `1` if unhealthy; `--json` for machines. Use this, not `status`, for supervisors and health probes.
- `3000 publish-test`: sends one clearly synthetic event (`project3000.selftest.published`, `synthetic: true`) to `OBEOS_EVENT_URL` (or `--url`) and exits `0` only if OBEOS accepted it. No camera needed.
- `3000 events`: lists recent events; `--limit N`, `--json` for JSON lines.

### Try it without a camera

```bash
3000 watch --source clip.mp4 --interval-seconds 0
3000 events
```

## OBEOS integration

3000 is an OBEOS component (`obeos.manifest.json`). With `OBEOS_EVENT_URL` set, motion and snapshot events are also sent to the OBEOS Event API through a durable local queue (default `~/.project3000/event-delivery.sqlite3`, override with `OBEOS_DELIVERY_DB`). Without it, 3000 runs fully standalone. See `docs/obeos-delivery.md`.

```bash
export OBEOS_EVENT_URL=http://127.0.0.1:8000/events/v1/publish
3000 health          # no camera needed
3000 publish-test    # one synthetic event; exit 0 = OBEOS accepted it
3000 watch
```

Events carry the local `snapshot_path`, not the image.

## Local data layout

Paths are relative to the current folder unless `THREE_THOUSAND_DATA_DIR` is set.

- `data/snapshots/*.jpg`: captured frames
- `data/events.sqlite3`: SQLite event database

## Safety

- No cloud or network requirement.
- Handles camera access failures gracefully.
- Does not require a webcam to run tests.