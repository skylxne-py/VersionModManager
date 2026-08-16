"""Version Mod Manager - entry point.

Run with ``--selftest`` to check that this machine (or this frozen build) has
everything the app needs: Qt plugins, writable app data, and network access.
The report is written to ``<app data>/selftest.txt``; add ``--quiet`` to skip
the dialog that a windowed build shows in place of console output.
"""

from __future__ import annotations

import sys

from PyQt6.QtWidgets import QApplication

from vmm import APP_NAME, APP_VERSION, paths
from vmm.config import Settings
from vmm.ui import icons, theme
from vmm.ui.main_window import MainWindow


def build_app() -> QApplication:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName("VersionModManager")
    app.setDesktopFileName("versionmodmanager")   # Wayland/GNOME window grouping
    app.setStyle("Fusion")
    app.setStyleSheet(theme.stylesheet(icons.write_qss_assets(paths.cache_dir())))
    return app


def selftest() -> int:
    """Report on this environment. Exit code 0 means everything needed is present.

    A windowed frozen build has no console, so the report is also written to the
    app data folder and shown in a dialog.
    """
    import platform

    problems: list[str] = []
    lines: list[str] = []

    def emit(text: str = "") -> None:
        lines.append(text)
        if sys.stdout is not None:
            try:
                print(text)
            except (OSError, ValueError):
                pass

    def check(label: str, ok: bool, detail: str = "", fatal: bool = True) -> None:
        emit(f"  [{'ok  ' if ok else 'FAIL'}] {label}" + (f"  -  {detail}" if detail else ""))
        if not ok and fatal:
            problems.append(label)

    emit(f"{APP_NAME} {APP_VERSION} - self test")
    emit(f"  python   {platform.python_version()} ({platform.machine()})")
    emit(f"  platform {platform.system()} {platform.release()}")
    emit(f"  frozen   {bool(getattr(sys, 'frozen', False))}")

    app = None
    emit("")
    emit("Qt")
    try:
        from PyQt6.QtCore import QT_VERSION_STR
        from PyQt6.QtGui import QImageReader

        app = build_app()
        check("Qt started and found a GUI platform plugin", True, f"Qt {QT_VERSION_STR}")
        formats = {bytes(f).decode() for f in QImageReader.supportedImageFormats()}
        check("webp decoder present (Modrinth mod icons)", "webp" in formats)
        check("svg decoder present (interface icons)", "svg" in formats)
        check("svg icons render", not icons.pixmap("layers", theme.C["accent"], 32).isNull())
        check("app icon bundled", paths.resource_path("assets", "icon.png").is_file(),
              fatal=False)
    except Exception as exc:  # noqa: BLE001 - this is the diagnostic
        check("Qt starts", False, repr(exc))

    emit("")
    emit("Storage")
    try:
        paths.ensure_dirs()
        probe = paths.app_data_dir() / ".write-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        check("app data folder is writable", True, str(paths.app_data_dir()))
    except OSError as exc:
        check("app data folder is writable", False, f"{paths.app_data_dir()} - {exc}")

    settings = Settings.load()
    check("Minecraft folder detected", paths.looks_like_minecraft_dir(settings.minecraft_path),
          str(settings.minecraft_path), fatal=False)
    emit("         (optional - it can be pointed anywhere in Settings)")

    emit("")
    emit("Network")
    try:
        from vmm import fabric
        versions = fabric.game_versions(stable_only=True)
        check("Fabric Meta reachable over TLS", bool(versions),
              f"{len(versions)} versions, newest {versions[0]['version']}" if versions else "")
    except Exception as exc:  # noqa: BLE001
        check("Fabric Meta reachable over TLS", False, repr(exc))

    try:
        from vmm import modrinth
        payload = modrinth.search("sodium", limit=1)
        check("Modrinth API reachable over TLS", payload.get("total_hits", 0) > 0,
              f"{payload.get('total_hits', 0)} hits")
    except Exception as exc:  # noqa: BLE001
        check("Modrinth API reachable over TLS", False, repr(exc))

    emit("")
    if problems:
        emit(f"{len(problems)} problem(s): " + "; ".join(problems))
    else:
        emit("All checks passed.")

    report = "\n".join(lines)
    try:
        paths.ensure_dirs()
        (paths.app_data_dir() / "selftest.txt").write_text(report, encoding="utf-8")
    except OSError:
        pass

    # No console to read: show it instead (unless the caller asked us not to).
    if app is not None and sys.stdout is None and "--quiet" not in sys.argv:
        from PyQt6.QtWidgets import QMessageBox

        box = QMessageBox()
        box.setWindowTitle(f"{APP_NAME} - self test")
        box.setIcon(QMessageBox.Icon.Warning if problems else QMessageBox.Icon.Information)
        box.setText("Some checks failed." if problems else "All checks passed.")
        box.setDetailedText(report)
        box.exec()

    return 1 if problems else 0


def main() -> int:
    if "--selftest" in sys.argv:
        return selftest()
    if "--version" in sys.argv:
        print(f"{APP_NAME} {APP_VERSION}")
        return 0

    paths.ensure_dirs()
    app = build_app()

    settings = Settings.load()
    settings.save()

    window = MainWindow(settings)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
