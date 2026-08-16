"""Installing Modrinth mods into a local version folder."""

from __future__ import annotations

from dataclasses import dataclass, field

from . import modrinth
from .library import ModFolder


@dataclass
class InstallReport:
    installed: list[str] = field(default_factory=list)
    replaced: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.installed) + len(self.replaced)


def install_version(
    folder: ModFolder,
    version_data: dict,
    game_version: str,
    loader: str = "fabric",
    with_dependencies: bool = True,
    progress=None,
) -> InstallReport:
    """Download a Modrinth version (and its required deps) into ``folder``."""
    report = InstallReport()

    targets = [version_data]
    if with_dependencies:
        installed_projects = {
            source.get("project_id")
            for source in folder.meta.get("sources", {}).values()
            if source.get("project_id")
        }
        installed_projects.discard(version_data.get("project_id"))
        deps, warnings = modrinth.resolve_dependencies(
            version_data, game_version, loader, skip_project_ids=installed_projects
        )
        targets.extend(deps)
        report.warnings.extend(warnings)

    total = len(targets)
    for index, target in enumerate(targets, start=1):
        name = target.get("name") or target.get("version_number") or "mod"
        if progress:
            progress(index, total, f"Downloading {name}...")

        file_info = modrinth.primary_file(target)
        if not file_info:
            report.warnings.append(f"{name} has no downloadable file.")
            continue

        filename = file_info["filename"]
        project_id = target.get("project_id", "")
        previous = folder.find_by_project(project_id) if project_id else None

        # Same file already present from the same project - nothing to do.
        if previous == filename and (folder.path / filename).is_file():
            report.skipped.append(filename)
            continue

        dest = folder.path / filename
        if dest.exists() and previous != filename:
            dest = folder.unique_path(filename)

        try:
            modrinth.download_file(
                file_info["url"], dest, file_info.get("hashes", {}).get("sha1", "")
            )
        except Exception as exc:  # noqa: BLE001 - reported to the user
            report.warnings.append(f"{name}: {exc}")
            continue

        if previous and previous != dest.name:
            folder.remove_mod(previous)
            report.replaced.append(dest.name)
        else:
            report.installed.append(dest.name)

        folder.record_source(dest.name, {
            "platform": "modrinth",
            "project_id": project_id,
            "version_id": target.get("id", ""),
            "version_number": target.get("version_number", ""),
            "title": target.get("name", ""),
            "game_versions": target.get("game_versions", []),
        })

    return report


def check_updates(folder: ModFolder, game_version: str, loader: str = "fabric") -> list[dict]:
    """Modrinth-sourced mods in the folder that have a newer compatible build.

    Each item: {filename, title, current, latest, version_data}
    """
    updates: list[dict] = []
    present = {p.name for p in folder.jar_paths()}
    for filename, source in folder.meta.get("sources", {}).items():
        if filename not in present or source.get("platform") != "modrinth":
            continue
        project_id = source.get("project_id")
        if not project_id:
            continue
        try:
            candidates = modrinth.project_versions(project_id, game_version, loader)
        except Exception:  # noqa: BLE001 - a single failure shouldn't stop the scan
            continue
        best = modrinth.pick_best_version(candidates)
        if not best or best.get("id") == source.get("version_id"):
            continue
        updates.append({
            "filename": filename,
            "title": source.get("title") or filename,
            "current": source.get("version_number", "?"),
            "latest": best.get("version_number", "?"),
            "version_data": best,
        })
    return updates
