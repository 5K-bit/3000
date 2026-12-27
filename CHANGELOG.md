# Changelog

## Unreleased

### Added
- Running `3000` with no command opens the live feed in a small window with motion detection (it used to print help; use `3000 --help`). `watch --show` does the same with options.
- `THREE_THOUSAND_DATA_DIR` sets where events and snapshots are stored.
- `scripts/install-command.ps1` makes `3000` work from any folder on Windows, including as a bare command in PowerShell.

## 0.2.0

### Added
- `--source` (or `THREE_THOUSAND_SOURCE`) on `status`, `snapshot` and `watch`: a camera index or a video file path. Lets 3000 run and be tested with no camera.
- `--source auto`: uses the camera (index 0 to 3) with the brightest picture. Opt-in; the default is still camera 0.
- `3000 health`: fast health check that never opens the camera or starts threads. Exit 1 only if the local store fails or the OBEOS delivery queue is unreadable; an unreachable OBEOS is not unhealthy.
- `3000 publish-test`: sends one synthetic event (`project3000.selftest.published`) to OBEOS and exits 0 only if accepted.
- `3000 diagnose`: tries every camera index and (on Windows) every capture backend, and reports opened/frames/size/brightness for each. Use it when the camera is "available" but the picture is black.
- `3000 events --json`: JSON lines output.
- `watch --cooldown-seconds` (default 5) and `--max-frames`.
- `snapshot` now records a `snapshot_created` event (with its brightness) and warns when the frame is nearly black (lens cover, privacy shutter, low light).
- `watch` prints a summary on exit: frames processed, peak motion vs threshold, mean brightness. `--warmup-frames` (default 5) discards the first camera frames.
- Windows CI job and `scripts/windows-check.ps1` end-to-end check script.

### Changed
- **`3000 status` now exits 1 when the source is unavailable** (it always exited 0 before). Use `3000 health` for supervisor health checks; `obeos.manifest.json` now does.
- On Windows, camera indexes open with the DirectShow backend first (falling back to the default). The default Media Foundation backend can open a webcam but fail to stream from it.

### Fixed
- Cameras are given a few warm-up frames before capture, so snapshots are no longer taken from the dark first frame some webcams return.
- Tests no longer write to the real `data/` folder.

### Upgrade notes
- Anything relying on `3000 status` exiting 0 without a camera must switch to `3000 health`.
- PowerShell reads a bare `3000` as a number: use `& 3000 status` or `python -m three_thousand.cli status`.

### Known limitations
- Motion detection is simple frame differencing; lighting changes can trigger it.
- Snapshots are kept forever (no retention policy).
- Events carry local snapshot paths, not image data.
