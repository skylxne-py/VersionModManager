"""Read mod metadata straight out of a .jar (fabric.mod.json / quilt.mod.json)."""

from __future__ import annotations

import json
import zipfile
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ModInfo:
    path: Path
    mod_id: str = ""
    name: str = ""
    version: str = ""
    description: str = ""
    authors: list[str] = field(default_factory=list)
    environment: str = "*"
    icon_data: bytes | None = None
    valid: bool = False

    @property
    def display_name(self) -> str:
        return self.name or self.mod_id or self.path.stem

    @property
    def subtitle(self) -> str:
        bits = []
        if self.version:
            bits.append(self.version)
        if self.authors:
            bits.append(", ".join(self.authors[:2]))
        return "  ·  ".join(bits)


def _as_authors(raw) -> list[str]:
    out: list[str] = []
    for entry in raw or []:
        if isinstance(entry, str):
            out.append(entry)
        elif isinstance(entry, dict) and entry.get("name"):
            out.append(str(entry["name"]))
    return out


def _icon_path(raw) -> str | None:
    """`icon` is either a path or a {size: path} map; take the largest."""
    if isinstance(raw, str):
        return raw
    if isinstance(raw, dict) and raw:
        def size_key(k):
            try:
                return int(k)
            except (TypeError, ValueError):
                return 0
        return str(raw[max(raw, key=size_key)])
    return None


def _load_manifest(zf: zipfile.ZipFile) -> dict | None:
    for candidate in ("fabric.mod.json", "quilt.mod.json"):
        try:
            raw = zf.read(candidate)
        except KeyError:
            continue
        try:
            # strict=False tolerates the raw control characters some mods ship.
            data = json.loads(raw.decode("utf-8", "replace"), strict=False)
        except ValueError:
            continue
        if candidate == "quilt.mod.json":
            data = data.get("quilt_loader", data)
            meta = data.get("metadata", {})
            data = {
                "id": data.get("id", ""),
                "version": data.get("version", ""),
                "name": meta.get("name", ""),
                "description": meta.get("description", ""),
                "authors": list((meta.get("contributors") or {}).keys()),
                "icon": meta.get("icon"),
            }
        if isinstance(data, dict):
            return data
    return None


def read_mod_info(path: Path) -> ModInfo:
    """Best-effort metadata for a jar. Never raises - unreadable jars come back invalid."""
    path = Path(path)
    info = ModInfo(path=path)
    try:
        with zipfile.ZipFile(path) as zf:
            data = _load_manifest(zf)
            if data is None:
                return info
            info.valid = True
            info.mod_id = str(data.get("id", ""))
            info.name = str(data.get("name", "") or "")
            info.version = str(data.get("version", "") or "")
            info.description = " ".join(str(data.get("description", "") or "").split())
            info.authors = _as_authors(data.get("authors"))
            info.environment = str(data.get("environment", "*") or "*")
            icon = _icon_path(data.get("icon"))
            if icon:
                try:
                    info.icon_data = zf.read(icon.lstrip("/"))
                except (KeyError, OSError):
                    info.icon_data = None
    except (zipfile.BadZipFile, OSError):
        return info
    return info


_cache: dict[tuple[str, int, int], ModInfo] = {}


def read_mod_info_cached(path: Path) -> ModInfo:
    path = Path(path)
    try:
        stat = path.stat()
        key = (str(path), int(stat.st_mtime), stat.st_size)
    except OSError:
        return ModInfo(path=path)
    hit = _cache.get(key)
    if hit is None:
        hit = read_mod_info(path)
        _cache[key] = hit
    return hit
