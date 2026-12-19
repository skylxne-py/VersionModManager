from __future__ import annotations

import json
import shlex
import shutil
import uuid
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from .library import Library, ModFolder, _same_file

CONFIG_FILE = "instance.json"
GAME_DIR = "minecraft"
SYNC_FILE = ".vmm-mods.json"

LOADER_AUTO = "auto"
LOADER_VANILLA = "vanilla"


def split_args(text: str) -> list[str]:
    lexer = shlex.shlex(text, posix=True)
    lexer.whitespace_split = True
    lexer.escape = ""
    lexer.commenters = ""
    try:
        return list(lexer)
    except ValueError as exc:
        raise ValueError("The JVM arguments contain an unclosed quote.") from exc


@dataclass
class InstanceConfig:
    id: str = ""
    loader: str = LOADER_AUTO
    memory_mb: int = 0
    jvm_args: str = ""
    java_path: str = ""
    width: int = 0
    height: int = 0


class Instance:
    def __init__(self, folder: ModFolder):
        self.folder = folder
        self.config = self._load()

    @property
    def name(self) -> str:
        return self.folder.name

    @property
    def game_dir(self) -> Path:
        return self.folder.path / GAME_DIR

    @property
    def is_new(self) -> bool:
        return not self.game_dir.is_dir()

    def _load(self) -> InstanceConfig:
        try:
            data = json.loads((self.folder.path / CONFIG_FILE).read_text(encoding="utf-8"))
            known = {f.name: type(f.default) for f in fields(InstanceConfig)}
            config = InstanceConfig(**{
                k: v for k, v in data.items() if k in known and isinstance(v, known[k])})
        except (OSError, ValueError, AttributeError):
            config = InstanceConfig()
        config.id = config.id or uuid.uuid4().hex
        return config

    def save(self) -> None:
        file = self.folder.path / CONFIG_FILE
        tmp = file.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(asdict(self.config), indent=2), encoding="utf-8")
        tmp.replace(file)

    def worlds(self) -> list[str]:
        saves = self.game_dir / "saves"
        if not saves.is_dir():
            return []
        return sorted(p.name for p in saves.iterdir() if p.is_dir())

    def sync_mods(self) -> None:
        mods_dir = self.game_dir / "mods"
        mods_dir.mkdir(parents=True, exist_ok=True)
        record = self.game_dir / SYNC_FILE
        try:
            managed = set(json.loads(record.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            managed = set()

        vanilla = self.config.loader == LOADER_VANILLA
        wanted = [] if vanilla else self.folder.enabled_filenames()
        try:
            for name in sorted(managed - set(wanted)):
                (mods_dir / name).unlink(missing_ok=True)
                managed.discard(name)
            for name in wanted:
                source, dest = self.folder.path / name, mods_dir / name
                if not _same_file(source, dest):
                    shutil.copy2(source, dest)
                managed.add(name)
        except OSError as exc:
            raise RuntimeError(
                f"Could not update the mods of {self.name}. If this instance is already "
                f"running, close it first. ({exc})") from exc
        finally:
            record.write_text(json.dumps(sorted(managed)), encoding="utf-8")


def duplicate(library: Library, folder: ModFolder, new_name: str) -> ModFolder:
    copy = library.duplicate(folder, new_name)
    instance = Instance(copy)
    # needs its own id or both share one launcher profile
    instance.config.id = uuid.uuid4().hex
    instance.save()
    return copy


IMPORTS = {
    "options": ("Game options and server list",
                ("options.txt", "optionsof.txt", "servers.dat")),
    "config": ("Mod settings (config folder)", ("config",)),
    "resourcepacks": ("Resource packs", ("resourcepacks",)),
    "shaderpacks": ("Shader packs", ("shaderpacks",)),
    "saves": ("Worlds", ("saves",)),
}


def _world_in_use(world: Path) -> bool:
    lock = world / "session.lock"
    if not lock.is_file():
        return False
    try:
        lock.read_bytes()
    except OSError:
        return True
    return False


def import_from(minecraft_dir: Path, game_dir: Path, keys: list[str],
                progress=None) -> tuple[int, list[str]]:
    copied = 0
    skipped: list[str] = []

    def copy(source: Path, dest: Path) -> None:
        nonlocal copied
        if dest.exists():
            return
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, dest)
            copied += 1
        except OSError:
            skipped.append(source.name)
        if progress and copied % 50 == 0:
            progress(0, 0, f"Copied {copied} files")

    def copy_tree(source: Path, dest: Path) -> None:
        for file in source.rglob("*"):
            if file.is_file():
                copy(file, dest / file.relative_to(source))

    game_dir.mkdir(parents=True, exist_ok=True)
    for key in keys:
        for name in IMPORTS[key][1]:
            source, dest = Path(minecraft_dir) / name, game_dir / name
            if source.is_file():
                copy(source, dest)
            elif key == "saves" and source.is_dir():
                for world in (p for p in source.iterdir() if p.is_dir()):
                    # merging into an existing or open world would corrupt it
                    if (dest / world.name).exists() or _world_in_use(world):
                        skipped.append(world.name)
                    else:
                        copy_tree(world, dest / world.name)
            elif source.is_dir():
                copy_tree(source, dest)
    return copied, skipped
