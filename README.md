# Version Mod Manager

A desktop app for keeping one mod folder per Minecraft version, playing each as
its own instance or applying it to Minecraft with a click, installing Fabric loaders, and downloading mods
from Modrinth without opening a browser.

![Fabric](https://img.shields.io/badge/loader-Fabric-dbd0b4) ![Python](https://img.shields.io/badge/python-3.10%2B-blue) ![License](https://img.shields.io/badge/license-MIT-green)

## Download

Grab the latest build from the [Releases page](../../releases/latest). No Python
or Qt install required.

| Download | Notes |
| --- | --- |
| `VersionModManager-<version>-windows-x64.zip` | **Recommended.** Unzip anywhere, run `VersionModManager.exe`. Starts in well under a second. |
| `VersionModManager.exe` | One portable file, nothing to unzip. Takes ~1.7 s to start, because it unpacks its Qt runtime to a temp folder on every launch. |

Windows SmartScreen will warn about an unrecognised publisher because the builds
aren't code-signed. *More info → Run anyway*, or build it yourself below.

## Running from source

**Windows**: double-click `run.bat`.
**macOS / Linux**: `chmod +x run.sh && ./run.sh`.

The first launch creates a virtual environment and installs dependencies; after
that it starts straight away. To run it manually:

```bat
.venv\Scripts\python.exe main.py          REM Windows
.venv/bin/python main.py                  #   macOS / Linux
```

### Checking a machine before you trust it

```bat
run.bat --selftest
```

This verifies the things that actually differ between computers: that Qt finds a
GUI platform plugin, that the webp and svg decoders are present, that the app
data folder is writable, and that both APIs are reachable over TLS. The report
is also written to `<app data>/selftest.txt`. Exit code 0 means all good.

## Building a standalone executable

```bat
python build.py                REM folder build -> dist/VersionModManager/  + .zip
python build.py --onefile      REM single file  -> dist/VersionModManager.exe
python build.py --both         REM both, which is what releases ship
python build.py --console      REM keep a console window attached
python build.py --no-zip       REM skip the archive
```

`build.py` regenerates the icon, then runs PyInstaller with ~30 unused Qt
modules excluded. Either result needs **neither Python nor Qt** on the target
machine.

The folder build is the default because it starts much faster. Measured on
Windows 11, time from launch to the window appearing, averaged over 3 runs:

| Build | Startup | On disk |
| --- | --- | --- |
| `--onedir` (default) | **~0.77 s** (~0.6 s once warm) | 95 MB folder / 38.3 MB zipped |
| `--onefile` | ~1.72 s | 38.5 MB |

The one-file executable has to unpack its entire Qt runtime to a temp directory
on every single launch; the folder build reads those files in place.

Build on the platform you're targeting. PyInstaller doesn't cross-compile, so a
Windows `.exe` has to be built on Windows, a Linux binary on Linux, and so on.

Verify a fresh build with:

```bat
dist\VersionModManager\VersionModManager.exe --selftest
```

A windowed build has no console, so it shows the report in a dialog and writes
it to `<app data>/selftest.txt`. Add `--quiet` to skip the dialog.

## Where your data lives

Nothing is stored next to the executable, so the app is safe to move or
reinstall:

| | Location |
| --- | --- |
| Windows | `%APPDATA%\VersionModManager\` |
| macOS | `~/Library/Application Support/VersionModManager/` |
| Linux | `$XDG_DATA_HOME/VersionModManager/` (or `~/.local/share/...`) |

The Minecraft folder is detected per-platform and can be pointed anywhere in
Settings, useful for MultiMC/Prism instances or a second install.

## How it works

Your mods live in a **library** outside of Minecraft, one folder per version:

```
%APPDATA%\VersionModManager\library\
    1.21.1\
        sodium-fabric-0.6.13.jar
        fabric-api-0.115.1.jar
        vmm.json          <- which mods are disabled, where each came from
    1.20.1\
        ...
```

Pressing **Apply to Minecraft** makes `.minecraft\mods` match the selected
folder. Nothing is ever lost: the current mods folder is copied into
`%APPDATA%\VersionModManager\backups\` first, and you can restore any snapshot
from Settings.

You can drop `.jar` files straight into a library folder in Explorer - the app
picks them up on its own.

## Playing a folder as an instance

**Play** runs a folder with its own game directory, so its worlds, options and
configs stay separate from `.minecraft` and from your other folders:

```
library\1.21.1\
    *.jar, vmm.json       the mods
    instance.json         loader, memory, JVM arguments, Java, window size
    minecraft\            worlds, options, configs, logs
```

The first launch offers to copy your options, server list, mod configs, packs or
worlds from `.minecraft`. Nothing is moved, and nothing in the instance is ever
overwritten. *Duplicate* copies an instance's worlds and *Delete folder* deletes
them; the confirmation lists them first.

| How | What happens | Servers |
| --- | --- | --- |
| **Through the Minecraft Launcher** (default) | Adds a launcher profile for the instance, then opens the launcher so you can press Play there. | Yes |
| **Offline** | Starts the game directly, downloading missing game files and Java from Mojang. | No, single-player only |

Choose the default in Settings, or use the arrow next to Play. Online play goes
through the launcher because it no longer stores a sign-in token that other apps
can read. The launcher only reads profiles when it starts, so close it before
playing a new or changed instance.

## The four pages

**Library**: your version folders and the mods inside them. Toggle individual
mods on and off, delete them, drag jars onto the window to add them, and apply
the folder to Minecraft. *Check updates* asks Modrinth whether anything you
installed through the app has a newer build.

**Browse mods**: searches Modrinth, filtered to Fabric and the version you're
targeting. *Install* grabs the newest compatible build plus any required
dependencies; *More → Choose version* lets you pin an exact one. Downloads are
verified against Modrinth's SHA-1 before being kept.

**Install Fabric**: does what the official Fabric installer does for a client
install: writes `versions\fabric-loader-<loader>-<version>\*.json` and registers
a profile in `launcher_profiles.json`. The Minecraft launcher downloads the
libraries itself the first time you launch that profile. Existing launcher
profiles are preserved.

**Settings**: folder locations, apply behaviour, and backups.

### Apply modes

| Mode | Behaviour |
| --- | --- |
| **Mirror** (default) | `.minecraft\mods` ends up exactly matching the version folder, anything else there is removed. |
| **Merge** | Only adds and updates. Nothing is ever deleted. |

## Layout

```
main.py               entry point (also hosts --selftest)
build.py              PyInstaller packaging
tools/make_icon.py    generates assets/icon.ico + icon.png from the UI glyph
vmm/
    paths.py          where everything lives
    config.py         settings
    tasks.py          thread-pool helper so the UI never blocks
    modinfo.py        reads fabric.mod.json out of a jar
    library.py        version folders, apply/sync, backups
    fabric.py         Fabric Meta API + loader installation
    modrinth.py       Modrinth API v2 client
    installer.py      downloading a mod and its dependencies
    instances.py      per-folder game directory and launch settings
    accounts.py       accounts from the official launcher
    mojang.py         game files, assets and Java from Mojang
    launcher.py       starting the game, directly or through the launcher
    ui/               theme, icons, widgets and the four pages
tests/                offline tests: python -m unittest discover tests
```

## Notes

- Fabric only. Forge/NeoForge mods aren't handled.
- Runs on Windows, macOS and Linux. Only the packaged `.exe` is Windows-specific,
  and that's just because of where it was built.
- From source it needs Python 3.10+ with PyQt6 and requests. The packaged build
  needs neither.
- Not affiliated with Mojang, Modrinth or FabricMC.

## License

[MIT](LICENSE), do what you like with it, just keep the copyright notice.

Mod metadata and downloads come from [Modrinth](https://modrinth.com); loader
metadata from [Fabric Meta](https://meta.fabricmc.net). Please respect their
terms of service.
