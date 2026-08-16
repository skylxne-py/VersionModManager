"""Modrinth API v2 client - search, versions, dependency resolution, downloads."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import requests

from . import USER_AGENT
from . import paths

API = "https://api.modrinth.com/v2"
_TIMEOUT = 30

SORT_OPTIONS = [
    ("Relevance", "relevance"),
    ("Downloads", "downloads"),
    ("Followers", "follows"),
    ("Recently updated", "updated"),
    ("Newest", "newest"),
]

_session: requests.Session | None = None


def session() -> requests.Session:
    global _session
    if _session is None:
        _session = requests.Session()
        _session.headers["User-Agent"] = USER_AGENT
    return _session


def _get(path: str, **params) -> dict | list:
    response = session().get(f"{API}{path}", params=params, timeout=_TIMEOUT)
    if response.status_code == 404:
        raise RuntimeError("Not found on Modrinth.")
    if response.status_code == 429:
        raise RuntimeError("Modrinth rate limit reached - wait a moment and try again.")
    response.raise_for_status()
    return response.json()


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------

def search(
    query: str = "",
    game_version: str = "",
    loader: str = "fabric",
    project_type: str = "mod",
    categories: list[str] | None = None,
    index: str = "relevance",
    offset: int = 0,
    limit: int = 20,
) -> dict:
    """Returns the raw search payload: hits, offset, limit, total_hits."""
    facets: list[list[str]] = []
    if project_type:
        facets.append([f"project_type:{project_type}"])
    if loader:
        facets.append([f"categories:{loader}"])
    if game_version:
        facets.append([f"versions:{game_version}"])
    for category in categories or []:
        facets.append([f"categories:{category}"])

    return _get(
        "/search",
        query=query or "",
        facets=json.dumps(facets),
        index=index,
        offset=max(0, offset),
        limit=max(1, min(limit, 100)),
    )


def project(project_id: str) -> dict:
    return _get(f"/project/{project_id}")


def projects(ids: list[str]) -> list[dict]:
    if not ids:
        return []
    return _get("/projects", ids=json.dumps(ids))


def project_versions(project_id: str, game_version: str = "", loader: str = "fabric") -> list[dict]:
    params: dict = {}
    if loader:
        params["loaders"] = json.dumps([loader])
    if game_version:
        params["game_versions"] = json.dumps([game_version])
    return _get(f"/project/{project_id}/version", **params)


def version(version_id: str) -> dict:
    return _get(f"/version/{version_id}")


def game_versions() -> list[dict]:
    """Modrinth's version tags, newest first (releases flagged via `major`)."""
    return _get("/tag/game_version")


# ---------------------------------------------------------------------------
# Version selection & dependencies
# ---------------------------------------------------------------------------

_TYPE_RANK = {"release": 3, "beta": 2, "alpha": 1}


def pick_best_version(versions: list[dict]) -> dict | None:
    """Prefer the newest release; fall back to beta/alpha when that's all there is."""
    if not versions:
        return None
    return max(
        versions,
        key=lambda v: (_TYPE_RANK.get(v.get("version_type", ""), 0), v.get("date_published", "")),
    )


def primary_file(version_data: dict) -> dict | None:
    files = version_data.get("files") or []
    if not files:
        return None
    for f in files:
        if f.get("primary"):
            return f
    return files[0]


def resolve_dependencies(
    version_data: dict,
    game_version: str,
    loader: str = "fabric",
    skip_project_ids: set[str] | None = None,
    max_depth: int = 4,
) -> tuple[list[dict], list[str]]:
    """Collect required dependency versions, depth-first.

    Returns ``(versions, warnings)``. Optional/incompatible deps are ignored.
    """
    skip = set(skip_project_ids or ())
    collected: list[dict] = []
    warnings: list[str] = []
    seen: set[str] = set()

    def walk(data: dict, depth: int) -> None:
        if depth > max_depth:
            return
        for dep in data.get("dependencies") or []:
            if dep.get("dependency_type") != "required":
                continue
            dep_project = dep.get("project_id")
            dep_version = dep.get("version_id")
            key = dep_version or dep_project
            if not key or key in seen:
                continue
            seen.add(key)
            if dep_project and dep_project in skip:
                continue

            try:
                if dep_version:
                    resolved = version(dep_version)
                else:
                    candidates = project_versions(dep_project, game_version, loader)
                    resolved = pick_best_version(candidates)
                    if resolved is None:
                        warnings.append(
                            f"No {loader} build for Minecraft {game_version} of a required "
                            f"dependency ({dep_project})."
                        )
                        continue
            except (requests.RequestException, RuntimeError) as exc:
                warnings.append(f"Could not resolve a dependency ({dep_project or dep_version}): {exc}")
                continue

            if resolved.get("project_id") in skip:
                continue
            skip.add(resolved.get("project_id", ""))
            collected.append(resolved)
            walk(resolved, depth + 1)

    walk(version_data, 0)
    return collected, warnings


# ---------------------------------------------------------------------------
# Downloads
# ---------------------------------------------------------------------------

def download_file(url: str, dest: Path, sha1: str = "", progress=None) -> Path:
    """Stream a file to ``dest``, verifying sha1 when provided."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")

    digest = hashlib.sha1()
    with session().get(url, stream=True, timeout=_TIMEOUT) as response:
        response.raise_for_status()
        total = int(response.headers.get("Content-Length") or 0)
        seen = 0
        with open(tmp, "wb") as handle:
            for block in response.iter_content(chunk_size=64 * 1024):
                if not block:
                    continue
                handle.write(block)
                digest.update(block)
                seen += len(block)
                if progress and total:
                    progress(seen, total, dest.name)

    if sha1 and digest.hexdigest() != sha1:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"Download of {dest.name} failed its integrity check.")

    tmp.replace(dest)
    return dest


def fetch_icon(url: str) -> bytes | None:
    """Icon bytes for a project, cached on disk. Returns None on any failure."""
    if not url:
        return None
    key = hashlib.sha1(url.encode("utf-8")).hexdigest()
    suffix = Path(url.split("?")[0]).suffix.lower()
    if suffix not in (".png", ".webp", ".jpg", ".jpeg", ".gif", ".svg"):
        suffix = ".png"
    cached = paths.icon_cache_dir() / f"{key}{suffix}"
    if cached.is_file():
        try:
            return cached.read_bytes()
        except OSError:
            pass
    try:
        response = session().get(url, timeout=_TIMEOUT)
        response.raise_for_status()
        data = response.content
    except requests.RequestException:
        return None
    try:
        paths.icon_cache_dir().mkdir(parents=True, exist_ok=True)
        cached.write_bytes(data)
    except OSError:
        pass
    return data
