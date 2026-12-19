from __future__ import annotations

import json
import shlex
import uuid
from dataclasses import asdict, dataclass, fields

from .library import Library, ModFolder

CONFIG_FILE = "instance.json"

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


def duplicate(library: Library, folder: ModFolder, new_name: str) -> ModFolder:
    copy = library.duplicate(folder, new_name)
    instance = Instance(copy)
    # needs its own id or both share one launcher profile
    instance.config.id = uuid.uuid4().hex
    instance.save()
    return copy
