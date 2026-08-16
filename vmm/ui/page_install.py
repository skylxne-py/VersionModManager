"""Install page - set up a Fabric loader profile, like the official installer."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QComboBox, QFrame, QGridLayout, QHBoxLayout, QProgressBar,
                             QVBoxLayout, QWidget)

from .. import fabric, paths, tasks
from . import theme, widgets as w
from .context import AppContext

C = theme.C


class InstallPage(QWidget):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self._busy = False
        self._loader_token = tasks.Latest()

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(14)

        heading = QVBoxLayout()
        heading.setSpacing(1)
        heading.addWidget(w.label("Install Fabric", "PageTitle"))
        heading.addWidget(w.label(
            "Adds a Fabric loader profile to your Minecraft launcher.", "PageSubtitle"))
        root.addLayout(heading)

        root.addWidget(self._build_form())
        root.addWidget(self._build_installed(), 1)

        ctx.settingsChanged.connect(self.reload_installed)

    # ---- form ---------------------------------------------------------
    def _build_form(self) -> QFrame:
        card = w.card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(13)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)

        grid.addWidget(w.label("MINECRAFT VERSION", "SectionTitle"), 0, 0, 1, 2)
        grid.addWidget(w.label("LOADER VERSION", "SectionTitle"), 0, 2, 1, 2)

        self.game_combo = QComboBox()
        self.game_combo.setMinimumWidth(180)
        self.game_combo.currentIndexChanged.connect(self._game_changed)
        grid.addWidget(self.game_combo, 1, 0, 1, 2)

        self.loader_combo = QComboBox()
        self.loader_combo.setMinimumWidth(180)
        grid.addWidget(self.loader_combo, 1, 2, 1, 2)

        self.snapshots = w.check_box("Show snapshots", self.ctx.settings.show_snapshots)
        self.snapshots.toggled.connect(self._snapshots_toggled)
        grid.addWidget(self.snapshots, 2, 0, 1, 2)

        self.unstable = w.check_box("Show unstable loaders", self.ctx.settings.show_unstable_loaders)
        self.unstable.toggled.connect(self._unstable_toggled)
        grid.addWidget(self.unstable, 2, 2, 1, 2)

        layout.addLayout(grid)
        layout.addWidget(w.divider())

        self.create_profile = w.check_box("Create a launcher profile", True)
        self.create_profile.setToolTip(
            "Adds an entry to the Minecraft launcher so you can pick this install from the dropdown.")
        layout.addWidget(self.create_profile)

        self.create_folder = w.check_box("Also create a matching mod folder", True)
        self.create_folder.setToolTip(
            "Creates a version folder in your library so you have somewhere to put mods.")
        layout.addWidget(self.create_folder)

        self.status = w.label("", "Muted", wrap=True)
        layout.addWidget(self.status)

        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.hide()
        layout.addWidget(self.progress)

        row = QHBoxLayout()
        self.hint = w.label("", "Muted")
        row.addWidget(self.hint)
        row.addStretch(1)
        self.install_btn = w.button("Install", "primary", "download")
        self.install_btn.clicked.connect(self.install)
        row.addWidget(self.install_btn)
        layout.addLayout(row)

        return card

    def _build_installed(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.addWidget(w.label("ALREADY INSTALLED", "SectionTitle"))
        header.addStretch(1)
        refresh = w.icon_button("refresh", "Rescan the versions folder", C["text_dim"])
        refresh.clicked.connect(self.reload_installed)
        header.addWidget(refresh)
        layout.addLayout(header)

        self.installed_host = QWidget()
        self.installed_layout = QVBoxLayout(self.installed_host)
        self.installed_layout.setContentsMargins(0, 0, 6, 0)
        self.installed_layout.setSpacing(6)
        self.installed_layout.addStretch(1)
        layout.addWidget(w.scroll_area(self.installed_host), 1)
        return panel

    # ---- data ---------------------------------------------------------
    def on_shown(self) -> None:
        if not self.game_combo.count():
            self.reload_game_versions()
        self.reload_installed()

    def reload_game_versions(self) -> None:
        self.status.setText("Loading versions from Fabric Meta...")
        tasks.run_task(
            fabric.game_versions, not self.snapshots.isChecked(),
            on_done=self._fill_games,
            on_error=lambda m: self.status.setText(f"Could not reach Fabric Meta: {m}"),
        )

    def _fill_games(self, versions: list) -> None:
        self.status.setText("")
        current = self.game_combo.currentText()
        self.game_combo.blockSignals(True)
        self.game_combo.clear()
        self.game_combo.addItems([v["version"] for v in versions])
        index = self.game_combo.findText(current)
        self.game_combo.setCurrentIndex(index if index >= 0 else 0)
        self.game_combo.blockSignals(False)
        self._game_changed()

    def _game_changed(self, *_args) -> None:
        game = self.game_combo.currentText().strip()
        if not game:
            return
        token = self._loader_token.next()
        self.loader_combo.clear()
        self.loader_combo.addItem("Loading...")
        self.loader_combo.setEnabled(False)

        def done(loaders):
            if not self._loader_token.is_current(token):
                return
            self.loader_combo.setEnabled(True)
            self.loader_combo.clear()
            self.loader_combo.addItems([entry["version"] for entry in loaders])
            self._update_hint()

        def failed(message):
            if not self._loader_token.is_current(token):
                return
            self.loader_combo.setEnabled(True)
            self.loader_combo.clear()
            self.status.setText(f"Could not load loader versions: {message}")

        tasks.run_task(
            fabric.loader_versions_for, game, not self.unstable.isChecked(),
            on_done=done, on_error=failed,
        )

    def _update_hint(self) -> None:
        game = self.game_combo.currentText().strip()
        loader = self.loader_combo.currentText().strip()
        if game and loader and fabric.is_installed(self.ctx.settings.minecraft_path, game, loader):
            self.hint.setText("This combination is already installed - installing again is safe.")
        else:
            self.hint.setText("")

    def _snapshots_toggled(self, checked: bool) -> None:
        self.ctx.settings.show_snapshots = checked
        self.ctx.settings.save()
        self.reload_game_versions()

    def _unstable_toggled(self, checked: bool) -> None:
        self.ctx.settings.show_unstable_loaders = checked
        self.ctx.settings.save()
        self._game_changed()

    def reload_installed(self) -> None:
        while self.installed_layout.count() > 1:
            item = self.installed_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        minecraft_dir = self.ctx.settings.minecraft_path
        if not paths.looks_like_minecraft_dir(minecraft_dir):
            empty = w.EmptyState(
                "alert", "Minecraft folder not found",
                f"{minecraft_dir}\nSet the right path in Settings.")
            open_settings = w.button("Open settings", "primary", "settings")
            open_settings.clicked.connect(lambda: self.ctx.navigate.emit("settings"))
            empty.add_action(open_settings)
            self.installed_layout.insertWidget(0, empty)
            return

        versions = fabric.installed_versions(minecraft_dir)
        if not versions:
            self.installed_layout.insertWidget(
                0, w.EmptyState("box", "No Fabric versions installed yet",
                                "Pick a version above and hit Install."))
            return

        for entry in versions:
            self.installed_layout.insertWidget(
                self.installed_layout.count() - 1, self._installed_row(entry))
        self._update_hint()

    def _installed_row(self, entry: dict) -> QFrame:
        card = w.card()
        layout = QHBoxLayout(card)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(10)

        column = QVBoxLayout()
        column.setSpacing(2)
        title = w.label(f"Minecraft {entry['game']}", "ModTitle")
        column.addWidget(title)
        column.addWidget(w.label(entry["id"], "Mono"))
        layout.addLayout(column, 1)

        if entry["loader"]:
            layout.addWidget(w.badge(f"LOADER {entry['loader']}", "accent"),
                             alignment=Qt.AlignmentFlag.AlignVCenter)

        make_folder = w.button("Add mod folder", "", "plus")
        make_folder.setToolTip(f"Create a library folder for Minecraft {entry['game']}")
        make_folder.clicked.connect(lambda: self._create_folder_for(entry["game"]))
        layout.addWidget(make_folder)
        return card

    def _create_folder_for(self, game_version: str) -> None:
        existing = self.ctx.library.get(game_version)
        if existing is not None:
            self.ctx.select(existing.name)
            self.ctx.navigate.emit("library")
            return
        try:
            folder = self.ctx.library.create(game_version, game_version)
        except (FileExistsError, OSError) as exc:
            self.ctx.notify(str(exc), "error")
            return
        self.ctx.select(folder.name)
        self.ctx.foldersChanged.emit()
        self.ctx.notify(f'Created mod folder "{folder.name}".', "success")
        self.ctx.navigate.emit("library")

    # ---- install ------------------------------------------------------
    def install(self) -> None:
        game = self.game_combo.currentText().strip()
        loader = self.loader_combo.currentText().strip()
        if not game or not loader or loader == "Loading...":
            self.ctx.notify("Pick a Minecraft version and a loader version first.", "error")
            return

        minecraft_dir = self.ctx.settings.minecraft_path
        if not paths.looks_like_minecraft_dir(minecraft_dir):
            self.ctx.notify(
                f"{minecraft_dir} doesn't look like a Minecraft folder. Set it in Settings.",
                "error")
            self.ctx.navigate.emit("settings")
            return

        self._set_busy(True)
        tasks.run_task(
            fabric.install, minecraft_dir, game, loader,
            create_profile=self.create_profile.isChecked(),
            on_done=lambda version_id: self._installed(version_id, game),
            on_error=self._failed,
            on_progress=lambda current, total, message: (
                self.progress.setMaximum(total),
                self.progress.setValue(current),
                self.status.setText(message),
            ),
        )

    def _installed(self, version_id: str, game_version: str) -> None:
        self._set_busy(False)
        self.status.setText(f"Installed {version_id}")
        message = f"Fabric installed for Minecraft {game_version}."
        if self.create_profile.isChecked():
            message += " Pick it from the launcher's version dropdown."

        if self.create_folder.isChecked() and self.ctx.library.get(game_version) is None:
            try:
                folder = self.ctx.library.create(game_version, game_version, version_id)
                self.ctx.select(folder.name)
                self.ctx.foldersChanged.emit()
                message += f'\nCreated mod folder "{folder.name}".'
            except (FileExistsError, OSError):
                pass

        self.ctx.notify(message, "success")
        self.reload_installed()

    def _failed(self, message: str) -> None:
        self._set_busy(False)
        self.status.setText("")
        self.ctx.notify(f"Install failed: {message}", "error")

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.progress.setVisible(busy)
        self.install_btn.setEnabled(not busy)
        self.install_btn.setText("Installing..." if busy else "Install")
