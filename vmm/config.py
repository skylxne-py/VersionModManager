"""Persisted user settings."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from . import paths


@dataclass
class Settings:
    minecraft_dir: str = ""
    library_dir: str = ""
    apply_mode: str = "sync"          # "sync" mirrors the folder, "merge" only adds
    backup_before_apply: bool = True
    backups_keep: int = 10
    show_snapshots: bool = False
    show_unstable_loaders: bool = False
    selected_folder: str = ""
    confirm_apply: bool = True
    window_geometry: list[int] = field(default_factory=list)

    # ---- derived ------------------------------------------------------
    @property
    def minecraft_path(self) -> Path:
        return Path(self.minecraft_dir) if self.minecraft_dir else paths.default_minecraft_dir()

    @property
    def library_path(self) -> Path:
        return Path(self.library_dir) if self.library_dir else paths.default_library_dir()

    @property
    def mods_path(self) -> Path:
        return self.minecraft_path / "mods"

    # ---- persistence --------------------------------------------------
    @classmethod
    def load(cls) -> "Settings":
        file = paths.settings_file()
        data: dict = {}
        if file.is_file():
            try:
                data = json.loads(file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
        known = {f.name for f in fields(cls)}
        settings = cls(**{k: v for k, v in data.items() if k in known})
        if not settings.minecraft_dir:
            settings.minecraft_dir = str(paths.default_minecraft_dir())
        if not settings.library_dir:
            settings.library_dir = str(paths.default_library_dir())
        return settings

    def save(self) -> None:
        paths.ensure_dirs()
        file = paths.settings_file()
        tmp = file.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        tmp.replace(file)
