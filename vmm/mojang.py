from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import sys
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

import requests

from . import USER_AGENT, paths

VERSION_MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
JAVA_MANIFEST = ("https://launchermeta.mojang.com/v1/products/java-runtime/"
                 "2ec0cc96c44e5a76b9c8b7c39df7210883d12871/all.json")
ASSET_HOST = "https://resources.download.minecraft.net"
LIBRARY_HOST = "https://libraries.minecraft.net/"
STORE_PACKAGE = "Microsoft.4297127D64EC6_8wekyb3d8bbwe"
_TIMEOUT = 30
_WORKERS = 12

cancelled = threading.Event()

_local = threading.local()


def _session() -> requests.Session:
    if not hasattr(_local, "session"):
        _local.session = requests.Session()
        _local.session.headers["User-Agent"] = USER_AGENT
    return _local.session


@dataclass(frozen=True)
class Download:
    url: str
    dest: Path
    sha1: str = ""
    size: int = 0
    executable: bool = False

    def present(self) -> bool:
        try:
            actual = self.dest.stat().st_size
        except OSError:
            return False
        return actual == self.size if self.size else actual > 0


def _fetch(item: Download) -> None:
    item.dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = item.dest.with_name(item.dest.name + ".part")
    for attempt in range(3):
        try:
            digest = hashlib.sha1()
            with _session().get(item.url, stream=True, timeout=_TIMEOUT) as response:
                response.raise_for_status()
                with open(tmp, "wb") as handle:
                    for block in response.iter_content(chunk_size=128 * 1024):
                        if cancelled.is_set():
                            raise RuntimeError("Cancelled.")
                        handle.write(block)
                        digest.update(block)
            if item.sha1 and digest.hexdigest() != item.sha1:
                raise OSError("integrity check failed")
            if item.executable and os.name != "nt":
                tmp.chmod(0o755)
            tmp.replace(item.dest)
            return
        except (requests.RequestException, OSError) as exc:
            tmp.unlink(missing_ok=True)
            if attempt == 2 or cancelled.is_set():
                raise RuntimeError(f"Could not download {item.dest.name}: {exc}") from exc
            time.sleep(0.5 * (attempt + 1))
        except RuntimeError:
            tmp.unlink(missing_ok=True)
            raise


def download_all(items: list[Download], label: str, progress=None) -> int:
    missing = list({i.dest: i for i in items if not i.present()}.values())
    if not missing:
        return 0
    total, last = len(missing), 0.0
    with ThreadPoolExecutor(_WORKERS) as pool:
        futures = [pool.submit(_fetch, item) for item in missing]
        try:
            for done, future in enumerate(as_completed(futures), start=1):
                future.result()
                now = time.monotonic()
                if progress and (now - last > 0.1 or done == total):
                    last = now
                    progress(done, total, f"{label} {done}/{total}")
        except BaseException:
            pool.shutdown(wait=False, cancel_futures=True)
            raise
    return total


def _get_json(url: str) -> dict:
    response = _session().get(url, timeout=_TIMEOUT)
    response.raise_for_status()
    return response.json()


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"{path.name} could not be read: {exc}") from exc


def _os_name() -> str:
    return {"win32": "windows", "darwin": "osx"}.get(sys.platform, "linux")


def _arch() -> str:
    machine = platform.machine().lower()
    if machine in ("arm64", "aarch64"):
        return "arm64"
    return "x86_64" if machine in ("amd64", "x86_64") else "x86"


def version_numbers(text: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", text))


def _os_matches(wanted: dict) -> bool:
    if wanted.get("name", _os_name()) != _os_name():
        return False
    if wanted.get("arch", _arch()) != _arch():
        return False
    version = platform.version()
    if "version" in wanted and not re.search(wanted["version"], version):
        return False
    limits = wanted.get("versionRange") or {}
    if "min" in limits and version_numbers(version) < version_numbers(limits["min"]):
        return False
    # max is exclusive, mojang reuses the same number as the next min
    return not ("max" in limits and version_numbers(version) >= version_numbers(limits["max"]))


def rules_allow(rules: list[dict] | None, features: dict | None = None) -> bool:
    if not rules:
        return True
    features = features or {}
    allowed = False
    for rule in rules:
        if not _os_matches(rule.get("os") or {}):
            continue
        wanted = rule.get("features") or {}
        if any(bool(features.get(k)) != bool(v) for k, v in wanted.items()):
            continue
        allowed = rule.get("action") == "allow"
    return allowed


def flatten_arguments(entries: list, features: dict | None = None) -> list[str]:
    out: list[str] = []
    for entry in entries:
        if isinstance(entry, str):
            out.append(entry)
        elif rules_allow(entry.get("rules"), features):
            value = entry.get("value", [])
            out.extend([value] if isinstance(value, str) else value)
    return out


def ensure_version_json(minecraft_dir: Path, version_id: str) -> dict:
    file = Path(minecraft_dir) / "versions" / version_id / f"{version_id}.json"
    if not file.is_file():
        manifest = _get_json(VERSION_MANIFEST)
        entry = next((v for v in manifest["versions"] if v["id"] == version_id), None)
        if entry is None:
            raise RuntimeError(f'Mojang has no Minecraft version called "{version_id}".')
        _fetch(Download(entry["url"], file, entry.get("sha1", "")))
    return _read_json(file)


def _library_key(library: dict) -> str:
    parts = library["name"].split("@")[0].split(":")
    return ":".join(parts[:2] + parts[3:])


def resolve_version(minecraft_dir: Path, version_id: str) -> dict:
    data = ensure_version_json(minecraft_dir, version_id)
    parent_id = data.get("inheritsFrom")
    if not parent_id:
        return {**data, "client_id": version_id}

    parent = resolve_version(minecraft_dir, parent_id)
    merged = {**parent, **{k: v for k, v in data.items() if v not in (None, "", [], {})}}

    own = data.get("libraries") or []
    replaced = {_library_key(lib) for lib in own}
    merged["libraries"] = own + [
        lib for lib in parent.get("libraries") or [] if _library_key(lib) not in replaced]

    ours, theirs = data.get("arguments") or {}, parent.get("arguments") or {}
    if ours or theirs:
        merged["arguments"] = {
            key: (theirs.get(key) or []) + (ours.get(key) or []) for key in {*ours, *theirs}}
    merged["client_id"] = parent["client_id"]
    merged["downloads"] = parent.get("downloads") or {}
    return merged


def maven_path(name: str) -> str:
    coords, _, extension = name.partition("@")
    group, artifact, version, *rest = coords.split(":")
    suffix = f"-{rest[0]}" if rest else ""
    return (f"{group.replace('.', '/')}/{artifact}/{version}/"
            f"{artifact}-{version}{suffix}.{extension or 'jar'}")


def library_files(minecraft_dir: Path, meta: dict) -> tuple[list[Download], list[Download]]:
    root = Path(minecraft_dir) / "libraries"
    classpath: list[Download] = []
    natives: list[Download] = []

    for library in meta.get("libraries") or []:
        if not rules_allow(library.get("rules")):
            continue
        downloads = library.get("downloads") or {}

        classifier = (library.get("natives") or {}).get(_os_name())
        if classifier:
            classifier = classifier.replace("${arch}", "32" if _arch() == "x86" else "64")
            found = (downloads.get("classifiers") or {}).get(classifier)
            if found:
                path = found.get("path") or maven_path(f"{library['name']}:{classifier}")
                natives.append(Download(found["url"], root / path,
                                        found.get("sha1", ""), found.get("size", 0)))

        artifact = downloads.get("artifact")
        if artifact:
            path = artifact.get("path") or maven_path(library["name"])
            classpath.append(Download(artifact.get("url", ""), root / path,
                                      artifact.get("sha1", ""), artifact.get("size", 0)))
        elif "downloads" not in library and not classifier:
            path = maven_path(library["name"])
            base = library.get("url") or LIBRARY_HOST
            classpath.append(Download(base.rstrip("/") + "/" + path, root / path,
                                      library.get("sha1", ""), library.get("size", 0)))
    return classpath, natives


def client_jar(minecraft_dir: Path, meta: dict) -> Download:
    versions = Path(minecraft_dir) / "versions"
    info = meta["downloads"].get("client") or {}

    def at(version_id: str) -> Download:
        return Download(info.get("url", ""), versions / version_id / f"{version_id}.jar",
                        info.get("sha1", ""), info.get("size", 0))

    main, beside_loader = at(meta["client_id"]), at(meta["id"])
    return beside_loader if not main.present() and beside_loader.present() else main


def extract_natives(archives: list[Download], target: Path) -> None:
    for name in ("java", "jna", "lwjgl", "netty"):
        (target / name).mkdir(parents=True, exist_ok=True)
    for archive in archives:
        with zipfile.ZipFile(archive.dest) as zf:
            for member in zf.infolist():
                name = Path(member.filename).name
                if not name.lower().endswith((".dll", ".so", ".dylib", ".jnilib")):
                    continue
                out = target / name
                # a running game locks its dlls
                if out.is_file() and out.stat().st_size == member.file_size:
                    continue
                out.write_bytes(zf.read(member))


def asset_index(minecraft_dir: Path, meta: dict) -> dict:
    info = meta.get("assetIndex")
    if not info:
        raise RuntimeError(f"{meta['id']} doesn't say which assets it needs.")
    file = Path(minecraft_dir) / "assets" / "indexes" / f"{info['id']}.json"
    download = Download(info["url"], file, info.get("sha1", ""), info.get("size", 0))
    if not download.present():
        _fetch(download)
    return _read_json(file)


def asset_files(minecraft_dir: Path, index: dict) -> list[Download]:
    objects = Path(minecraft_dir) / "assets" / "objects"
    return [
        Download(f"{ASSET_HOST}/{o['hash'][:2]}/{o['hash']}",
                 objects / o["hash"][:2] / o["hash"], o["hash"], o.get("size", 0))
        for o in index.get("objects", {}).values()
    ]


def legacy_assets(minecraft_dir: Path, index: dict, game_dir: Path) -> Path:
    assets = Path(minecraft_dir) / "assets"
    if index.get("map_to_resources"):
        target = Path(game_dir) / "resources"
    elif index.get("virtual"):
        target = assets / "virtual" / "legacy"
    else:
        return assets
    for name, info in index.get("objects", {}).items():
        dest = target / name
        if not dest.is_file():
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(assets / "objects" / info["hash"][:2] / info["hash"], dest)
    return target


def log_config(minecraft_dir: Path, meta: dict) -> Download | None:
    info = ((meta.get("logging") or {}).get("client") or {}).get("file")
    if not info:
        return None
    return Download(info["url"], Path(minecraft_dir) / "assets" / "log_configs" / info["id"],
                    info.get("sha1", ""), info.get("size", 0))


def _java_platforms() -> list[str]:
    arch = _arch()
    if sys.platform == "win32":
        return {"arm64": ["windows-arm64", "windows-x64"], "x86_64": ["windows-x64"]}.get(
            arch, ["windows-x86"])
    if sys.platform == "darwin":
        return ["mac-os-arm64", "mac-os"] if arch == "arm64" else ["mac-os"]
    return ["linux"] if arch == "x86_64" else ["linux-i386"]


def _java_binary(home: Path) -> Path:
    if sys.platform == "win32":
        return home / "bin" / "javaw.exe"
    if sys.platform == "darwin":
        return home / "jre.bundle" / "Contents" / "Home" / "bin" / "java"
    return home / "bin" / "java"


def store_launcher_data() -> Path:
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    return local / "Packages" / STORE_PACKAGE


def legacy_launcher_dir() -> Path:
    program_files = os.environ.get("ProgramFiles(x86)") or r"C:\Program Files (x86)"
    return Path(program_files) / "Minecraft Launcher"


def launcher_runtimes(minecraft_dir: Path) -> list[Path]:
    roots = [Path(minecraft_dir) / "runtime"]
    if sys.platform == "win32":
        roots.append(store_launcher_data() / "LocalCache" / "Local" / "runtime")
        roots.append(legacy_launcher_dir() / "runtime")
    return roots


def find_java(minecraft_dir: Path, component: str) -> Path | None:
    own = paths.runtime_dir() / component
    if (own / ".complete").is_file() and _java_binary(own).is_file():
        return _java_binary(own)
    for root in launcher_runtimes(minecraft_dir):
        for name in _java_platforms():
            binary = _java_binary(root / component / name / component)
            if binary.is_file():
                return binary
    return None


def install_java(component: str, progress=None) -> Path:
    listing = _get_json(JAVA_MANIFEST)
    entry = next((listing[name][component][0] for name in _java_platforms()
                  if (listing.get(name) or {}).get(component)), None)
    if entry is None:
        raise RuntimeError(f"Mojang has no {component} for this computer. "
                           "Set a Java path in the launch settings.")

    home = paths.runtime_dir() / component
    files = _get_json(entry["manifest"]["url"])["files"]
    downloads = []
    for name, info in files.items():
        if info["type"] != "file":
            continue
        raw = info["downloads"]["raw"]
        if raw.get("size"):
            downloads.append(Download(raw["url"], home / name, raw.get("sha1", ""),
                                      raw["size"], info.get("executable", False)))
        else:
            (home / name).parent.mkdir(parents=True, exist_ok=True)
            (home / name).touch()
    download_all(downloads, "Java", progress)
    for name, info in files.items():
        link = home / name
        if info["type"] == "link" and not link.exists():
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(info["target"])
    (home / ".complete").write_text(entry["version"]["name"], encoding="utf-8")
    return _java_binary(home)


def ensure_java(minecraft_dir: Path, meta: dict, progress=None) -> Path:
    component = (meta.get("javaVersion") or {}).get("component") or "jre-legacy"
    return find_java(minecraft_dir, component) or install_java(component, progress)
