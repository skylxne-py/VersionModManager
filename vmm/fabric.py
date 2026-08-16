"""Fabric loader installation, driven by meta.fabricmc.net.

This reproduces what the official Fabric installer does for a client install:
write ``versions/<id>/<id>.json`` (an ``inheritsFrom`` profile) and register a
profile in ``launcher_profiles.json``. Libraries and the inherited client jar
are fetched by the Minecraft launcher itself on first run.
"""

from __future__ import annotations

import base64
import json
import re
import struct
import zlib
from datetime import datetime, timezone
from pathlib import Path

import requests

from . import USER_AGENT

META = "https://meta.fabricmc.net/v2"
_TIMEOUT = 30

_session: requests.Session | None = None


def session() -> requests.Session:
    global _session
    if _session is None:
        _session = requests.Session()
        _session.headers["User-Agent"] = USER_AGENT
    return _session


# ---------------------------------------------------------------------------
# Metadata
# ---------------------------------------------------------------------------

def game_versions(stable_only: bool = True) -> list[dict]:
    """Minecraft versions Fabric supports, newest first."""
    data = session().get(f"{META}/versions/game", timeout=_TIMEOUT).json()
    if stable_only:
        data = [v for v in data if v.get("stable")]
    return data


def loader_versions(stable_only: bool = True) -> list[dict]:
    data = session().get(f"{META}/versions/loader", timeout=_TIMEOUT).json()
    if stable_only:
        data = [v for v in data if v.get("stable")]
    return data


def loader_versions_for(game_version: str, stable_only: bool = True) -> list[dict]:
    """Loaders known to work with a given Minecraft version."""
    url = f"{META}/versions/loader/{game_version}"
    data = session().get(url, timeout=_TIMEOUT).json()
    out = [entry["loader"] for entry in data if "loader" in entry]
    if stable_only:
        out = [v for v in out if v.get("stable")]
    return out


def profile_json(game_version: str, loader_version: str) -> dict:
    url = f"{META}/versions/loader/{game_version}/{loader_version}/profile/json"
    response = session().get(url, timeout=_TIMEOUT)
    if response.status_code == 400:
        raise RuntimeError(f"Fabric has no loader {loader_version} for Minecraft {game_version}.")
    response.raise_for_status()
    return response.json()


# ---------------------------------------------------------------------------
# Installed versions
# ---------------------------------------------------------------------------

_VERSION_RE = re.compile(r"^fabric-loader-(?P<loader>.+?)-(?P<game>[^-]+(?:-.+)?)$")


def installed_versions(minecraft_dir: Path) -> list[dict]:
    """Fabric version profiles already present in .minecraft/versions."""
    versions_dir = Path(minecraft_dir) / "versions"
    if not versions_dir.is_dir():
        return []
    found = []
    for entry in versions_dir.iterdir():
        if not entry.is_dir() or not entry.name.startswith("fabric-loader-"):
            continue
        if not (entry / f"{entry.name}.json").is_file():
            continue
        match = _VERSION_RE.match(entry.name)
        found.append({
            "id": entry.name,
            "loader": match.group("loader") if match else "",
            "game": match.group("game") if match else "",
        })
    found.sort(key=lambda v: v["id"], reverse=True)
    return found


def is_installed(minecraft_dir: Path, game_version: str, loader_version: str) -> bool:
    version_id = f"fabric-loader-{loader_version}-{game_version}"
    return (Path(minecraft_dir) / "versions" / version_id / f"{version_id}.json").is_file()


# ---------------------------------------------------------------------------
# Launcher profile icon (small generated PNG, no image library needed)
# ---------------------------------------------------------------------------

def _png(width: int, height: int, rows: list[list[tuple[int, int, int]]]) -> bytes:
    raw = b"".join(b"\x00" + b"".join(bytes(px) for px in row) for row in rows)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


def _profile_icon() -> str:
    """A 64x64 Fabric-coloured tile, as a data URI the launcher accepts."""
    size = 64
    base = (219, 208, 180)      # fabric tan
    dark = (170, 158, 128)
    edge = (110, 100, 80)
    rows = []
    for y in range(size):
        row = []
        for x in range(size):
            if x < 3 or y < 3 or x >= size - 3 or y >= size - 3:
                row.append(edge)
            elif ((x // 8) + (y // 8)) % 2 == 0:
                row.append(base)
            else:
                row.append(dark)
        rows.append(row)
    return "data:image/png;base64," + base64.b64encode(_png(size, size, rows)).decode("ascii")


# ---------------------------------------------------------------------------
# Install
# ---------------------------------------------------------------------------

def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _write_launcher_profile(minecraft_dir: Path, version_id: str, game_version: str) -> None:
    file = Path(minecraft_dir) / "launcher_profiles.json"
    data: dict = {}
    if file.is_file():
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise RuntimeError(
                f"launcher_profiles.json could not be read ({exc}). "
                "Open the Minecraft launcher once, then try again."
            ) from exc
    if not isinstance(data, dict):
        raise RuntimeError("launcher_profiles.json is not in the expected format.")

    profiles = data.setdefault("profiles", {})
    data.setdefault("version", 3)
    data.setdefault("settings", {})

    key = f"fabric-loader-{game_version}"
    existing = profiles.get(key, {})
    profiles[key] = {
        "name": key,
        "type": "custom",
        "created": existing.get("created", _now_iso()),
        "lastUsed": existing.get("lastUsed", _now_iso()),
        "lastVersionId": version_id,
        "icon": existing.get("icon") or _profile_icon(),
    }

    tmp = file.with_suffix(".json.vmmtmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(file)


def install(
    minecraft_dir: Path,
    game_version: str,
    loader_version: str,
    create_profile: bool = True,
    progress=None,
) -> str:
    """Install a Fabric loader profile. Returns the version id."""
    minecraft_dir = Path(minecraft_dir)

    def tick(step: int, message: str) -> None:
        if progress:
            progress(step, 4, message)

    tick(1, "Fetching profile from Fabric Meta...")
    profile = profile_json(game_version, loader_version)
    version_id = profile.get("id") or f"fabric-loader-{loader_version}-{game_version}"

    tick(2, f"Writing {version_id}...")
    version_dir = minecraft_dir / "versions" / version_id
    version_dir.mkdir(parents=True, exist_ok=True)
    target = version_dir / f"{version_id}.json"
    tmp = target.with_suffix(".json.vmmtmp")
    tmp.write_text(json.dumps(profile, indent=2), encoding="utf-8")
    tmp.replace(target)

    if create_profile:
        tick(3, "Registering launcher profile...")
        _write_launcher_profile(minecraft_dir, version_id, game_version)
    else:
        tick(3, "Skipped launcher profile")

    tick(4, "Done")
    return version_id
