from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from . import APP_SLUG, APP_VERSION, fabric, mojang, paths
from .accounts import Account
from .instances import LOADER_AUTO, LOADER_VANILLA, Instance, split_args


class LauncherRunning(RuntimeError):
    pass


def ensure_loader(minecraft_dir: Path, instance: Instance) -> str:
    game = instance.folder.game_version
    if not game:
        raise RuntimeError("Set this folder's Minecraft version first (folder options).")
    wanted = instance.config.loader
    if wanted == LOADER_VANILLA:
        return game

    if wanted == LOADER_AUTO:
        installed = [v for v in fabric.installed_versions(minecraft_dir) if v["game"] == game]
        if installed:
            return max(installed, key=lambda v: mojang.version_numbers(v["loader"]))["id"]
        available = fabric.loader_versions_for(game) or fabric.loader_versions_for(game, False)
        if not available:
            raise RuntimeError(f"Fabric doesn't support Minecraft {game}. Choose “No loader” "
                               "in the launch settings to play without mods.")
        wanted = available[0]["version"]
    if not fabric.is_installed(minecraft_dir, game, wanted):
        return fabric.install(minecraft_dir, game, wanted, create_profile=False)
    return f"fabric-loader-{wanted}-{game}"


def user_jvm_args(meta: dict, instance: Instance) -> list[str]:
    config = instance.config
    custom = split_args(config.jvm_args)
    defaults = mojang.flatten_arguments((meta.get("arguments") or {}).get("default-user-jvm") or [])
    args = custom or defaults
    if config.memory_mb:
        args = [a for a in args if not a.startswith(("-Xmx", "-Xms"))]
        return args + [f"-Xmx{config.memory_mb}M"]
    if not defaults and not any(a.startswith("-Xmx") for a in custom):
        return args + ["-Xmx2G"]
    return args


def build_command(java: Path, meta: dict, instance: Instance, account: Account,
                  minecraft_dir: Path, classpath: list[Path], natives: Path,
                  game_assets: Path) -> list[str]:
    config = instance.config
    resized = bool(config.width and config.height)
    token = account.token if account.online else "0"
    values = {
        "auth_player_name": account.name,
        "auth_uuid": account.uuid,
        "auth_access_token": token,
        "auth_session": f"token:{token}:{account.uuid}",
        "auth_xuid": "",
        "clientid": "",
        "user_type": "msa",
        "user_properties": "{}",
        "version_name": meta["id"],
        "version_type": meta.get("type", "release"),
        "game_directory": str(minecraft_dir),
        "assets_root": str(Path(minecraft_dir) / "assets"),
        "game_assets": str(game_assets),
        "assets_index_name": meta["assetIndex"]["id"],
        "natives_directory": str(natives),
        "library_directory": str(Path(minecraft_dir) / "libraries"),
        "classpath_separator": os.pathsep,
        "classpath": os.pathsep.join(str(p) for p in classpath),
        "launcher_name": APP_SLUG,
        "launcher_version": APP_VERSION,
        "resolution_width": str(config.width),
        "resolution_height": str(config.height),
    }

    def fill(arguments: list[str]) -> list[str]:
        out = []
        for argument in arguments:
            for key, value in values.items():
                argument = argument.replace("${" + key + "}", value)
            out.append(argument)
        return out

    features = {"has_custom_resolution": resized}
    arguments = meta.get("arguments") or {}
    jvm = mojang.flatten_arguments(arguments.get("jvm") or [], features) or [
        "-Djava.library.path=${natives_directory}",
        "-Dminecraft.launcher.brand=${launcher_name}",
        "-Dminecraft.launcher.version=${launcher_version}",
        "-cp", "${classpath}"]
    logging = mojang.log_config(minecraft_dir, meta)
    if logging:
        jvm.append(meta["logging"]["client"]["argument"].replace("${path}", str(logging.dest)))

    if meta.get("minecraftArguments"):
        game = meta["minecraftArguments"].split()
        if resized:
            game += ["--width", "${resolution_width}", "--height", "${resolution_height}"]
    else:
        game = mojang.flatten_arguments(arguments.get("game") or [], features)

    return [str(java), *user_jvm_args(meta, instance), *fill(jvm), meta["mainClass"], *fill(game)]


@dataclass
class RunningGame:
    process: subprocess.Popen
    game_dir: Path
    started: float
    stopped: bool = False

    def exit_code(self) -> int | None:
        return self.process.poll()

    def stop(self) -> None:
        self.stopped = True
        self.process.terminate()

    def failure_log(self) -> Path | None:
        reports = [p for p in (self.game_dir / "crash-reports").glob("*.txt")
                   if p.stat().st_mtime >= self.started]
        if reports:
            return max(reports, key=lambda p: p.stat().st_mtime)
        for name in ("latest.log", "vmm-output.log"):
            log = self.game_dir / "logs" / name
            if log.is_file() and log.stat().st_mtime >= self.started:
                return log
        return None


def _switch_mods(apply_mods) -> None:
    try:
        apply_mods()
    except (OSError, RuntimeError) as exc:
        raise RuntimeError("Could not switch mods. If Minecraft is already running, "
                           f"close it first. ({exc})") from exc


def prepare(minecraft_dir: Path, instance: Instance, account: Account, apply_mods,
            progress=None) -> list[str]:
    minecraft_dir = Path(minecraft_dir)

    def say(message: str) -> None:
        if progress:
            progress(0, 0, message)

    say("Checking version...")
    meta = mojang.resolve_version(minecraft_dir, ensure_loader(minecraft_dir, instance))
    if instance.config.java_path:
        java = Path(instance.config.java_path)
        if not java.is_file():
            raise RuntimeError(f"The Java set for this version doesn't exist: {java}")
    else:
        java = mojang.ensure_java(minecraft_dir, meta, progress)

    say("Checking files...")
    libraries, native_archives = mojang.library_files(minecraft_dir, meta)
    client = mojang.client_jar(minecraft_dir, meta)
    logging = mojang.log_config(minecraft_dir, meta)
    mojang.download_all([*libraries, *native_archives, client, *([logging] if logging else [])],
                        "Game files", progress)
    index = mojang.asset_index(minecraft_dir, meta)
    mojang.download_all(mojang.asset_files(minecraft_dir, index), "Assets", progress)

    say("Switching mods...")
    _switch_mods(apply_mods)
    game_assets = mojang.legacy_assets(minecraft_dir, index, minecraft_dir)
    natives = paths.cache_dir() / "natives" / meta["client_id"]
    mojang.extract_natives(native_archives, natives)

    classpath = list(dict.fromkeys([item.dest for item in libraries] + [client.dest]))
    return build_command(java, meta, instance, account, minecraft_dir, classpath,
                         natives, game_assets)


def start(minecraft_dir: Path, instance: Instance, account: Account, apply_mods,
          progress=None) -> RunningGame:
    command = prepare(minecraft_dir, instance, account, apply_mods, progress)
    logs = Path(minecraft_dir) / "logs"
    logs.mkdir(parents=True, exist_ok=True)

    flags = 0
    if sys.platform == "win32":
        flags = subprocess.CREATE_NO_WINDOW
        if getattr(sys, "frozen", False):
            # java would inherit PyInstaller's dll path otherwise
            import ctypes
            ctypes.windll.kernel32.SetDllDirectoryW(None)
    started = time.time() - 2
    with open(logs / "vmm-output.log", "wb") as output:
        process = subprocess.Popen(
            command, cwd=minecraft_dir, stdin=subprocess.DEVNULL,
            stdout=output, stderr=subprocess.STDOUT, creationflags=flags)
    return RunningGame(process, Path(minecraft_dir), started)


def _program_paths() -> list[str]:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        pids = (wintypes.DWORD * 8192)()
        used = wintypes.DWORD()
        ctypes.WinDLL("psapi").EnumProcesses(pids, ctypes.sizeof(pids), ctypes.byref(used))
        found = []
        for pid in pids[:used.value // ctypes.sizeof(wintypes.DWORD)]:
            handle = kernel32.OpenProcess(0x1000, False, pid)
            if not handle:
                continue
            buffer = ctypes.create_unicode_buffer(1024)
            length = wintypes.DWORD(len(buffer))
            if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(length)):
                found.append(buffer.value)
            kernel32.CloseHandle(handle)
        return found
    if sys.platform == "darwin":
        listing = subprocess.run(["ps", "-axo", "comm="], capture_output=True, text=True)
        return listing.stdout.splitlines()
    found = []
    for link in Path("/proc").glob("[0-9]*/exe"):
        try:
            found.append(os.readlink(link))
        except OSError:
            continue
    return found


def game_is_running(minecraft_dir: Path, java_path: str = "") -> bool:
    # goes by program path only, the command line would contain the login token
    roots = [*mojang.launcher_runtimes(minecraft_dir), paths.runtime_dir()]
    prefixes = tuple(os.path.normcase(str(root)) + os.sep for root in roots)
    custom = os.path.normcase(java_path) if java_path else None
    for program in map(os.path.normcase, _program_paths()):
        if program == custom or program.startswith(prefixes):
            return True
    return False


def launcher_is_running() -> bool:
    if sys.platform != "win32":
        return False
    try:
        listing = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace",
            timeout=15, creationflags=subprocess.CREATE_NO_WINDOW).stdout.lower()
    except (OSError, subprocess.SubprocessError):
        return False
    return '"minecraft.exe"' in listing or '"minecraftlauncher.exe"' in listing


def _launcher_command() -> list[str] | None:
    if sys.platform == "win32":
        if mojang.store_launcher_data().is_dir():
            return ["explorer.exe", rf"shell:AppsFolder\{mojang.STORE_PACKAGE}!Minecraft"]
        legacy = mojang.legacy_launcher_dir() / "MinecraftLauncher.exe"
        return [str(legacy)] if legacy.is_file() else None
    if sys.platform == "darwin":
        return ["open", "-a", "Minecraft"]
    found = shutil.which("minecraft-launcher")
    return [found] if found else None


def profile_key(instance: Instance) -> str:
    return f"vmm-{instance.config.id}"


def launcher_profile(minecraft_dir: Path, instance: Instance, version_id: str) -> dict:
    config = instance.config
    profile = {
        "name": instance.name,
        "type": "custom",
        "lastVersionId": version_id,
    }
    if config.memory_mb or config.jvm_args.strip():
        meta = mojang.resolve_version(minecraft_dir, version_id)
        profile["javaArgs"] = subprocess.list2cmdline(user_jvm_args(meta, instance))
    if config.java_path:
        profile["javaDir"] = config.java_path
    if config.width and config.height:
        profile["resolution"] = {"width": config.width, "height": config.height}
    return profile


def hand_off(minecraft_dir: Path, instance: Instance, apply_mods, progress=None) -> str:
    command = _launcher_command()
    if command is None:
        raise RuntimeError("The official Minecraft Launcher isn't installed.")
    if progress:
        progress(0, 0, "Preparing version...")

    version_id = ensure_loader(minecraft_dir, instance)
    wanted = launcher_profile(minecraft_dir, instance, version_id)
    key = profile_key(instance)
    current = fabric.read_launcher_profiles(minecraft_dir).get("profiles", {}).get(key, {})
    compared = {*wanted, "gameDir", "javaArgs", "javaDir", "resolution"}
    running = launcher_is_running()
    if running and any(current.get(k) != wanted.get(k) for k in compared):
        raise LauncherRunning(
            "Close the Minecraft Launcher, then press Play again. It only picks up "
            "new or changed versions when it starts.")

    _switch_mods(apply_mods)
    instance.save()
    if not running:
        fabric.write_launcher_profile(minecraft_dir, key, wanted)
    subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return instance.name
