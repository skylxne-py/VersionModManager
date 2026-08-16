"""The local mod library: one folder per Minecraft/Fabric version."""

from __future__ import annotations

import json
import re
import shutil
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import paths
from .modinfo import ModInfo, read_mod_info_cached

META_FILE = "vmm.json"
INVALID_NAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def sanitize_folder_name(name: str) -> str:
    cleaned = INVALID_NAME_CHARS.sub("_", (name or "").strip()).strip(" .")
    return cleaned[:64] or "Untitled"


@dataclass
class ModEntry:
    filename: str
    path: Path
    enabled: bool
    source: dict | None
    info: ModInfo

    @property
    def size(self) -> int:
        try:
            return self.path.stat().st_size
        except OSError:
            return 0


@dataclass
class ApplyPlan:
    """What an apply would do, computed before anything is touched."""
    to_copy: list[str] = field(default_factory=list)      # added or updated
    to_remove: list[str] = field(default_factory=list)    # deleted from mods/ (sync only)
    unchanged: list[str] = field(default_factory=list)

    @property
    def is_noop(self) -> bool:
        return not self.to_copy and not self.to_remove


@dataclass
class ApplyResult:
    copied: int = 0
    removed: int = 0
    unchanged: int = 0
    backup: Path | None = None


class ModFolder:
    """A single version folder holding jars plus a small metadata sidecar."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._meta: dict | None = None

    # ---- identity -----------------------------------------------------
    @property
    def name(self) -> str:
        return self.path.name

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<ModFolder {self.name}>"

    # ---- metadata -----------------------------------------------------
    @property
    def meta(self) -> dict:
        if self._meta is None:
            file = self.path / META_FILE
            data: dict = {}
            if file.is_file():
                try:
                    data = json.loads(file.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    data = {}
            data.setdefault("game_version", self._guess_game_version())
            data.setdefault("loader_version", "")
            data.setdefault("disabled", [])
            data.setdefault("sources", {})
            data.setdefault("created", datetime.now().isoformat(timespec="seconds"))
            self._meta = data
        return self._meta

    def _guess_game_version(self) -> str:
        """Folders are usually named after the version, so use that as the default."""
        match = re.search(r"\d+\.\d+(\.\d+)?", self.name)
        return match.group(0) if match else ""

    def save_meta(self) -> None:
        self.path.mkdir(parents=True, exist_ok=True)
        file = self.path / META_FILE
        tmp = file.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.meta, indent=2), encoding="utf-8")
        tmp.replace(file)

    @property
    def game_version(self) -> str:
        return self.meta.get("game_version", "")

    @game_version.setter
    def game_version(self, value: str) -> None:
        self.meta["game_version"] = value
        self.save_meta()

    @property
    def loader_version(self) -> str:
        return self.meta.get("loader_version", "")

    @loader_version.setter
    def loader_version(self, value: str) -> None:
        self.meta["loader_version"] = value
        self.save_meta()

    # ---- mods ---------------------------------------------------------
    def jar_paths(self) -> list[Path]:
        if not self.path.is_dir():
            return []
        return sorted(
            (p for p in self.path.iterdir() if p.is_file() and p.suffix.lower() == ".jar"),
            key=lambda p: p.name.lower(),
        )

    def mods(self) -> list[ModEntry]:
        disabled = set(self.meta.get("disabled", []))
        sources = self.meta.get("sources", {})
        entries = [
            ModEntry(
                filename=p.name,
                path=p,
                enabled=p.name not in disabled,
                source=sources.get(p.name),
                info=read_mod_info_cached(p),
            )
            for p in self.jar_paths()
        ]
        entries.sort(key=lambda e: e.info.display_name.lower())
        return entries

    def enabled_filenames(self) -> list[str]:
        disabled = set(self.meta.get("disabled", []))
        return [p.name for p in self.jar_paths() if p.name not in disabled]

    def count(self) -> tuple[int, int]:
        """(enabled, total)"""
        jars = self.jar_paths()
        disabled = set(self.meta.get("disabled", []))
        return sum(1 for p in jars if p.name not in disabled), len(jars)

    def set_enabled(self, filename: str, enabled: bool) -> None:
        disabled = set(self.meta.get("disabled", []))
        if enabled:
            disabled.discard(filename)
        else:
            disabled.add(filename)
        self.meta["disabled"] = sorted(disabled)
        self.save_meta()

    def set_all_enabled(self, enabled: bool) -> None:
        self.meta["disabled"] = [] if enabled else [p.name for p in self.jar_paths()]
        self.save_meta()

    def remove_mod(self, filename: str) -> None:
        target = self.path / filename
        if target.is_file():
            target.unlink()
        self.meta.get("sources", {}).pop(filename, None)
        disabled = [d for d in self.meta.get("disabled", []) if d != filename]
        self.meta["disabled"] = disabled
        self.save_meta()

    def unique_path(self, filename: str) -> Path:
        """Avoid clobbering an existing jar with a different one."""
        target = self.path / filename
        if not target.exists():
            return target
        stem, suffix = target.stem, target.suffix
        for n in range(2, 1000):
            candidate = self.path / f"{stem} ({n}){suffix}"
            if not candidate.exists():
                return candidate
        return self.path / f"{stem}-{int(time.time())}{suffix}"

    def import_jar(self, src: Path) -> str:
        """Copy an external jar into this folder; returns the stored filename."""
        src = Path(src)
        self.path.mkdir(parents=True, exist_ok=True)
        dest = self.unique_path(src.name)
        shutil.copy2(src, dest)
        return dest.name

    def record_source(self, filename: str, source: dict) -> None:
        self.meta.setdefault("sources", {})[filename] = source
        self.save_meta()

    def find_by_project(self, project_id: str) -> str | None:
        """Filename already installed from this Modrinth project, if any."""
        existing = {p.name for p in self.jar_paths()}
        for filename, source in self.meta.get("sources", {}).items():
            if source.get("project_id") == project_id and filename in existing:
                return filename
        return None


class Library:
    """Manages the collection of version folders on disk."""

    def __init__(self, root: Path):
        self.root = Path(root)

    def ensure(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)

    def folders(self) -> list[ModFolder]:
        if not self.root.is_dir():
            return []
        found = [ModFolder(p) for p in self.root.iterdir() if p.is_dir()]
        found.sort(key=lambda f: _version_sort_key(f.name), reverse=True)
        return found

    def get(self, name: str) -> ModFolder | None:
        path = self.root / name
        return ModFolder(path) if path.is_dir() else None

    def create(self, name: str, game_version: str = "", loader_version: str = "") -> ModFolder:
        self.ensure()
        safe = sanitize_folder_name(name)
        path = self.root / safe
        if path.exists():
            raise FileExistsError(f'A folder named "{safe}" already exists.')
        path.mkdir(parents=True)
        folder = ModFolder(path)
        folder.meta["game_version"] = game_version or folder.meta.get("game_version", "")
        folder.meta["loader_version"] = loader_version
        folder.save_meta()
        return folder

    def rename(self, folder: ModFolder, new_name: str) -> ModFolder:
        safe = sanitize_folder_name(new_name)
        if safe == folder.name:
            return folder
        target = self.root / safe
        if target.exists():
            raise FileExistsError(f'A folder named "{safe}" already exists.')
        folder.path.rename(target)
        return ModFolder(target)

    def delete(self, folder: ModFolder) -> None:
        shutil.rmtree(folder.path)

    def duplicate(self, folder: ModFolder, new_name: str) -> ModFolder:
        safe = sanitize_folder_name(new_name)
        target = self.root / safe
        if target.exists():
            raise FileExistsError(f'A folder named "{safe}" already exists.')
        shutil.copytree(folder.path, target)
        return ModFolder(target)


def _version_sort_key(name: str) -> tuple:
    """Sort 1.21.4 above 1.9 (and non-numeric names last)."""
    numbers = [int(n) for n in re.findall(r"\d+", name)[:4]]
    return (1 if numbers else 0, numbers + [0] * (4 - len(numbers)), name.lower())


# ---------------------------------------------------------------------------
# Applying a folder to the real Minecraft mods directory
# ---------------------------------------------------------------------------

def _same_file(a: Path, b: Path) -> bool:
    try:
        sa, sb = a.stat(), b.stat()
    except OSError:
        return False
    # copy2 preserves mtime, so size + mtime is a reliable "already copied" check.
    return sa.st_size == sb.st_size and abs(sa.st_mtime - sb.st_mtime) < 2


def plan_apply(folder: ModFolder, mods_dir: Path, mode: str = "sync") -> ApplyPlan:
    mods_dir = Path(mods_dir)
    plan = ApplyPlan()
    wanted = folder.enabled_filenames()

    present = set()
    if mods_dir.is_dir():
        present = {p.name for p in mods_dir.iterdir() if p.is_file() and p.suffix.lower() == ".jar"}

    for filename in wanted:
        src = folder.path / filename
        dest = mods_dir / filename
        if dest.is_file() and _same_file(src, dest):
            plan.unchanged.append(filename)
        else:
            plan.to_copy.append(filename)

    if mode == "sync":
        plan.to_remove = sorted(present - set(wanted))

    return plan


def backup_mods_dir(mods_dir: Path, keep: int = 10) -> Path | None:
    """Snapshot the current mods folder. Returns the backup path, or None if empty."""
    mods_dir = Path(mods_dir)
    if not mods_dir.is_dir():
        return None
    jars = [p for p in mods_dir.iterdir() if p.is_file() and p.suffix.lower() == ".jar"]
    if not jars:
        return None

    paths.backups_dir().mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    dest = paths.backups_dir() / f"mods_{stamp}"
    n = 2
    while dest.exists():
        dest = paths.backups_dir() / f"mods_{stamp}_{n}"
        n += 1
    dest.mkdir(parents=True)
    for jar in jars:
        shutil.copy2(jar, dest / jar.name)

    prune_backups(keep)
    return dest


def list_backups() -> list[Path]:
    root = paths.backups_dir()
    if not root.is_dir():
        return []
    return sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name, reverse=True)


def prune_backups(keep: int) -> None:
    if keep <= 0:
        return
    for old in list_backups()[keep:]:
        shutil.rmtree(old, ignore_errors=True)


def restore_backup(backup: Path, mods_dir: Path) -> int:
    """Replace the mods folder contents with a backup. Returns jars restored."""
    backup, mods_dir = Path(backup), Path(mods_dir)
    mods_dir.mkdir(parents=True, exist_ok=True)
    for existing in mods_dir.iterdir():
        if existing.is_file() and existing.suffix.lower() == ".jar":
            existing.unlink()
    count = 0
    for jar in backup.iterdir():
        if jar.is_file() and jar.suffix.lower() == ".jar":
            shutil.copy2(jar, mods_dir / jar.name)
            count += 1
    return count


def apply_folder(
    folder: ModFolder,
    mods_dir: Path,
    mode: str = "sync",
    backup: bool = True,
    keep: int = 10,
    progress=None,
) -> ApplyResult:
    """Copy the folder's enabled mods into ``mods_dir``.

    In "sync" mode the mods folder ends up mirroring the version folder exactly;
    in "merge" mode nothing is ever deleted. A backup is taken first by default.
    """
    mods_dir = Path(mods_dir)
    plan = plan_apply(folder, mods_dir, mode)
    result = ApplyResult(unchanged=len(plan.unchanged))

    total = len(plan.to_copy) + len(plan.to_remove) + 1
    step = 0

    def tick(message: str) -> None:
        nonlocal step
        step += 1
        if progress:
            progress(step, total, message)

    if backup:
        result.backup = backup_mods_dir(mods_dir, keep)
    tick("Backed up current mods" if result.backup else "Preparing")

    mods_dir.mkdir(parents=True, exist_ok=True)

    for filename in plan.to_remove:
        target = mods_dir / filename
        try:
            target.unlink()
            result.removed += 1
        except OSError as exc:
            raise RuntimeError(f"Could not remove {filename}: {exc}") from exc
        tick(f"Removed {filename}")

    for filename in plan.to_copy:
        src = folder.path / filename
        dest = mods_dir / filename
        try:
            shutil.copy2(src, dest)
            result.copied += 1
        except OSError as exc:
            raise RuntimeError(f"Could not copy {filename}: {exc}") from exc
        tick(f"Copied {filename}")

    return result
