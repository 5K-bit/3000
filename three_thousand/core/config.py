from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _default_data_dir() -> Path:
    """THREE_THOUSAND_DATA_DIR lets 3000 run from any folder without scattering data/ around."""
    return Path(os.environ.get("THREE_THOUSAND_DATA_DIR") or "data")


@dataclass(slots=True)
class AppConfig:
    data_dir: Path = field(default_factory=_default_data_dir)
    snapshots_subdir: str = "snapshots"
    database_name: str = "events.sqlite3"
    camera_index: int | str = 0
    motion_area_threshold: float = 0.02
    cooldown_seconds: float = 5.0

    @property
    def snapshots_dir(self) -> Path:
        return self.data_dir / self.snapshots_subdir

    @property
    def database_path(self) -> Path:
        return self.data_dir / self.database_name

    def ensure_paths(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
