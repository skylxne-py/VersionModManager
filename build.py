from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from vmm import APP_VERSION  # noqa: E402

NAME = "VersionModManager"

EXCLUDE_QT = [
    "PyQt6.QtQml", "PyQt6.QtQuick", "PyQt6.QtQuick3D", "PyQt6.QtQuickWidgets",
    "PyQt6.QtMultimedia", "PyQt6.QtMultimediaWidgets", "PyQt6.QtSpatialAudio",
    "PyQt6.QtWebSockets", "PyQt6.QtWebChannel", "PyQt6.QtBluetooth", "PyQt6.QtNfc",
    "PyQt6.QtPositioning", "PyQt6.QtSerialPort", "PyQt6.QtSql", "PyQt6.QtTest",
    "PyQt6.QtDesigner", "PyQt6.QtHelp", "PyQt6.QtCharts", "PyQt6.QtDataVisualization",
    "PyQt6.QtRemoteObjects", "PyQt6.QtSensors", "PyQt6.QtTextToSpeech",
    "PyQt6.QtOpenGL", "PyQt6.QtOpenGLWidgets", "PyQt6.QtPdf", "PyQt6.QtPdfWidgets",
    "PyQt6.QtStateMachine", "PyQt6.Qt3DCore", "PyQt6.QtNetworkAuth",
]
EXCLUDE_OTHER = ["tkinter", "unittest", "pydoc_data", "numpy", "PIL", "PySide6", "PyQt5"]


def run(command: list[str]) -> None:
    printable = " ".join(f'"{c}"' if " " in c else c for c in command)
    print(f"\n$ {printable}\n", flush=True)
    result = subprocess.run(command, cwd=ROOT)
    if result.returncode != 0:
        raise SystemExit(f"\nBuild failed (exit {result.returncode}).")


def ensure_pyinstaller() -> None:
    import importlib.util

    if importlib.util.find_spec("PyInstaller") is None:
        print("PyInstaller not found - installing it into this interpreter...")
        run([sys.executable, "-m", "pip", "install", "pyinstaller"])


def platform_tag() -> str:
    system = {"Windows": "windows", "Darwin": "macos", "Linux": "linux"}.get(
        platform.system(), platform.system().lower())
    arch = {"AMD64": "x64", "x86_64": "x64", "arm64": "arm64", "aarch64": "arm64"}.get(
        platform.machine(), platform.machine().lower())
    return f"{system}-{arch}"


def folder_size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def pyinstaller_command(onefile: bool, console: bool) -> list[str]:
    icon = ROOT / "assets" / ("icon.ico" if sys.platform == "win32" else "icon.png")
    command = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--name", NAME,
        "--onefile" if onefile else "--onedir",
        "--console" if console else "--windowed",
        "--icon", str(icon),
        "--add-data", f"{ROOT / 'assets'}{os.pathsep}assets",
        "--specpath", str(ROOT / "build"),
    ]
    for module in EXCLUDE_QT + EXCLUDE_OTHER:
        command += ["--exclude-module", module]
    command.append(str(ROOT / "main.py"))
    return command


def make_zip(source: Path, archive: Path) -> None:
    archive.parent.mkdir(parents=True, exist_ok=True)
    archive.unlink(missing_ok=True)
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for file in sorted(source.rglob("*")):
            if file.is_file():
                zf.write(file, file.relative_to(source.parent))


def main() -> int:
    onefile = "--onefile" in sys.argv
    both = "--both" in sys.argv
    console = "--console" in sys.argv
    make_archive = "--no-zip" not in sys.argv

    ensure_pyinstaller()

    run([sys.executable, str(ROOT / "tools" / "make_icon.py")])

    for stale in (ROOT / "build", ROOT / "dist"):
        shutil.rmtree(stale, ignore_errors=True)

    suffix = ".exe" if sys.platform == "win32" else ""
    artifacts: list[tuple[str, Path, int]] = []

    if not onefile or both:
        run(pyinstaller_command(onefile=False, console=console))
        payload = ROOT / "dist" / NAME
        artifacts.append(("folder", payload, folder_size(payload)))
        if make_archive:
            archive = ROOT / "dist" / f"{NAME}-{APP_VERSION}-{platform_tag()}.zip"
            make_zip(payload, archive)
            artifacts.append(("zip", archive, archive.stat().st_size))

    if onefile or both:
        run(pyinstaller_command(onefile=True, console=console))
        single = ROOT / "dist" / f"{NAME}{suffix}"
        artifacts.append(("onefile", single, single.stat().st_size))

    print("\n" + "=" * 62)
    print(f"  Built {NAME} {APP_VERSION} on {platform.system()} {platform.machine()}")
    print("=" * 62)
    for kind, path, size in artifacts:
        print(f"  {kind:<8} {size / 1_048_576:>7.1f} MB   {path}")

    launcher = ROOT / "dist" / NAME / f"{NAME}{suffix}"
    if launcher.is_file():
        print(f"\n  Verify with:  \"{launcher}\" --selftest")
    return 0


if __name__ == "__main__":
    sys.exit(main())
