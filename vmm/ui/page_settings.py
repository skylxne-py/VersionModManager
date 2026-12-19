from __future__ import annotations

import webbrowser
from pathlib import Path

from PyQt6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QFileDialog, QFrame,
                             QHBoxLayout, QLineEdit, QRadioButton, QSpinBox, QVBoxLayout, QWidget)

from .. import APP_VERSION, accounts, library as lib, paths
from . import theme, widgets as w
from .context import AppContext

C = theme.C


def section(title: str, description: str = "") -> tuple[QFrame, QVBoxLayout]:
    card = w.card()
    layout = QVBoxLayout(card)
    layout.setContentsMargins(18, 15, 18, 15)
    layout.setSpacing(10)
    head = w.label(title)
    head.setStyleSheet("font-size: 14px; font-weight: 700;")
    layout.addWidget(head)
    if description:
        layout.addWidget(w.label(description, "Muted", wrap=True))
    return card, layout


class PathRow(QWidget):
    def __init__(self, value: str, on_change, parent=None):
        super().__init__(parent)
        self._on_change = on_change

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)

        self.input = QLineEdit(value)
        self.input.editingFinished.connect(lambda: self._on_change(self.input.text().strip()))
        layout.addWidget(self.input, 1)

        browse = w.button("Browse", "", "folder")
        browse.clicked.connect(self._browse)
        layout.addWidget(browse)

        open_btn = w.button("Open", "", "external")
        open_btn.clicked.connect(
            lambda: paths.open_in_file_manager(Path(self.input.text().strip())))
        layout.addWidget(open_btn)

    def _browse(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Choose folder", self.input.text().strip())
        if chosen:
            self.input.setText(chosen)
            self._on_change(chosen)

    def set_value(self, value: str) -> None:
        self.input.setText(value)


class SettingsPage(QWidget):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx

        host = QWidget()
        layout = QVBoxLayout(host)
        layout.setContentsMargins(22, 18, 28, 24)
        layout.setSpacing(14)

        heading = QVBoxLayout()
        heading.setSpacing(1)
        heading.addWidget(w.label("Settings", "PageTitle"))
        heading.addWidget(w.label("Where things live and what happens when you apply.",
                                  "PageSubtitle"))
        layout.addLayout(heading)

        layout.addWidget(self._build_paths())
        layout.addWidget(self._build_play())
        layout.addWidget(self._build_apply())
        layout.addWidget(self._build_backups())
        layout.addWidget(self._build_about())
        layout.addStretch(1)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(w.scroll_area(host))

    def _build_paths(self) -> QFrame:
        card, layout = section("Folders")

        layout.addWidget(w.label("MINECRAFT FOLDER", "SectionTitle"))
        self.minecraft_row = PathRow(self.ctx.settings.minecraft_dir, self._set_minecraft)
        layout.addWidget(self.minecraft_row)
        self.minecraft_status = w.label("", "Muted", wrap=True)
        layout.addWidget(self.minecraft_status)

        layout.addSpacing(4)
        layout.addWidget(w.label("MOD LIBRARY FOLDER", "SectionTitle"))
        layout.addWidget(w.label(
            "Holds one subfolder per Minecraft version. You can drop jars in here directly.",
            "Muted", wrap=True))
        self.library_row = PathRow(self.ctx.settings.library_dir, self._set_library)
        layout.addWidget(self.library_row)

        self._refresh_minecraft_status()
        return card

    def _set_minecraft(self, value: str) -> None:
        if not value or value == self.ctx.settings.minecraft_dir:
            return
        self.ctx.settings.minecraft_dir = value
        self.ctx.save_settings()
        self._refresh_minecraft_status()
        self._refresh_accounts()
        self.ctx.notify("Minecraft folder updated.", "success")

    def _set_library(self, value: str) -> None:
        if not value or value == self.ctx.settings.library_dir:
            return
        self.ctx.settings.library_dir = value
        self.ctx.settings.save()
        self.ctx.rebuild_library()
        self.ctx.settingsChanged.emit()
        self.ctx.notify("Library folder updated.", "success")

    def _refresh_minecraft_status(self) -> None:
        path = self.ctx.settings.minecraft_path
        mods = self.ctx.settings.mods_path
        if paths.looks_like_minecraft_dir(path):
            count = 0
            if mods.is_dir():
                count = sum(1 for p in mods.iterdir()
                            if p.is_file() and p.suffix.lower() == ".jar")
            self.minecraft_status.setText(
                f"✓ Looks good. mods folder currently holds {count} jar"
                f"{'' if count == 1 else 's'}.")
            self.minecraft_status.setStyleSheet(f"color: {C['success']}; font-size: 12px;")
        else:
            self.minecraft_status.setText(
                "✕ No versions folder or launcher_profiles.json here - this probably isn't "
                "a Minecraft directory.")
            self.minecraft_status.setStyleSheet(f"color: {C['danger']}; font-size: 12px;")

    def _build_play(self) -> QFrame:
        card, layout = section(
            "Playing", "Accounts come from the official Minecraft Launcher.")

        layout.addWidget(w.label("ACCOUNT", "SectionTitle"))
        self.account_combo = QComboBox()
        self.account_combo.activated.connect(self._set_account)
        layout.addWidget(self.account_combo)
        self.account_status = w.label("", "Muted", wrap=True)
        layout.addWidget(self.account_status)

        layout.addWidget(w.label("WHAT PLAY DOES", "SectionTitle"))
        self.play_group = QButtonGroup(self)
        self.launcher_radio = QRadioButton(
            "Open the Minecraft Launcher with this instance - works on servers")
        self.offline_radio = QRadioButton("Start the game right away, offline - single-player only")
        offline = self.ctx.settings.play_mode == "offline"
        self.offline_radio.setChecked(offline)
        self.launcher_radio.setChecked(not offline)
        for radio in (self.launcher_radio, self.offline_radio):
            self.play_group.addButton(radio)
            layout.addWidget(radio)
        self.offline_radio.toggled.connect(self._set_play_mode)

        self._refresh_accounts()
        return card

    def _refresh_accounts(self) -> None:
        found = accounts.load_accounts(self.ctx.settings.minecraft_path)
        current = accounts.pick(found, self.ctx.settings.account)
        self.account_combo.clear()
        for account in found:
            self.account_combo.addItem(account.name, account.uuid)
        self.account_combo.setEnabled(bool(found))
        if current is None:
            self.account_status.setText(
                "No account that owns Minecraft was found. Sign in to the official launcher once.")
            return
        self.account_combo.setCurrentIndex(self.account_combo.findData(current.uuid))
        self.account_status.setText(
            "Signed in - Play starts the game directly, servers included."
            if current.online else
            "The launcher no longer shares its sign-in with other apps, so servers and Realms "
            "need the game to be started through it. The account chosen here is used for "
            "offline play.")

    def _set_account(self, _index: int) -> None:
        self.ctx.settings.account = self.account_combo.currentData() or ""
        self.ctx.settings.save()
        self._refresh_accounts()

    def _set_play_mode(self, offline: bool) -> None:
        self.ctx.settings.play_mode = "offline" if offline else "launcher"
        self.ctx.settings.save()

    def _build_apply(self) -> QFrame:
        card, layout = section(
            "Applying mods",
            "What happens to your Minecraft mods folder when you press Apply.")

        self.mode_group = QButtonGroup(self)
        self.sync_radio = QRadioButton("Mirror - make the mods folder match the version folder exactly")
        self.merge_radio = QRadioButton("Merge - only add and update, never delete")
        self.sync_radio.setChecked(self.ctx.settings.apply_mode == "sync")
        self.merge_radio.setChecked(self.ctx.settings.apply_mode != "sync")
        self.mode_group.addButton(self.sync_radio)
        self.mode_group.addButton(self.merge_radio)
        self.sync_radio.toggled.connect(self._set_mode)
        layout.addWidget(self.sync_radio)
        layout.addWidget(self.merge_radio)

        layout.addWidget(w.divider())

        self.backup_check = w.check_box(
            "Back up the mods folder before every apply",
            self.ctx.settings.backup_before_apply)
        self.backup_check.toggled.connect(self._set_backup)
        layout.addWidget(self.backup_check)

        keep_row = QHBoxLayout()
        keep_row.setSpacing(8)
        keep_row.addWidget(w.label("Keep the last", "Dim"))
        self.keep_spin = QSpinBox()
        self.keep_spin.setRange(1, 100)
        self.keep_spin.setValue(self.ctx.settings.backups_keep)
        self.keep_spin.setFixedWidth(70)
        self.keep_spin.valueChanged.connect(self._set_keep)
        keep_row.addWidget(self.keep_spin)
        keep_row.addWidget(w.label("backups", "Dim"))
        keep_row.addStretch(1)
        layout.addLayout(keep_row)

        self.confirm_check = w.check_box(
            "Ask for confirmation before applying", self.ctx.settings.confirm_apply)
        self.confirm_check.toggled.connect(self._set_confirm)
        layout.addWidget(self.confirm_check)
        return card

    def _set_mode(self, _checked: bool) -> None:
        self.ctx.settings.apply_mode = "sync" if self.sync_radio.isChecked() else "merge"
        self.ctx.settings.save()

    def _set_backup(self, checked: bool) -> None:
        self.ctx.settings.backup_before_apply = checked
        self.ctx.settings.save()

    def _set_keep(self, value: int) -> None:
        self.ctx.settings.backups_keep = value
        self.ctx.settings.save()

    def _set_confirm(self, checked: bool) -> None:
        self.ctx.settings.confirm_apply = checked
        self.ctx.settings.save()

    def _build_backups(self) -> QFrame:
        card, layout = section(
            "Backups",
            "Snapshots of your Minecraft mods folder, taken automatically before each apply.")

        self.backup_host = QWidget()
        self.backup_layout = QVBoxLayout(self.backup_host)
        self.backup_layout.setContentsMargins(0, 0, 0, 0)
        self.backup_layout.setSpacing(6)
        layout.addWidget(self.backup_host)

        row = QHBoxLayout()
        refresh = w.button("Refresh", "", "refresh")
        refresh.clicked.connect(self.reload_backups)
        row.addWidget(refresh)
        open_btn = w.button("Open backups folder", "", "folder")
        open_btn.clicked.connect(lambda: paths.open_in_file_manager(paths.backups_dir()))
        row.addWidget(open_btn)
        row.addStretch(1)
        layout.addLayout(row)

        self.reload_backups()
        return card

    def reload_backups(self) -> None:
        while self.backup_layout.count():
            item = self.backup_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        backups = lib.list_backups()
        if not backups:
            self.backup_layout.addWidget(w.label("No backups yet.", "Muted"))
            return

        for backup in backups[:8]:
            self.backup_layout.addWidget(self._backup_row(backup))

    def _backup_row(self, backup: Path) -> QWidget:
        row_widget = QWidget()
        row = QHBoxLayout(row_widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(9)

        count = sum(1 for p in backup.iterdir() if p.suffix.lower() == ".jar")
        stamp = backup.name.replace("mods_", "").replace("_", " ")
        row.addWidget(w.label(stamp, "Mono"))
        row.addWidget(w.badge(f"{count} JARS"))
        row.addStretch(1)

        restore = w.button("Restore")
        restore.clicked.connect(lambda: self._restore(backup, count))
        row.addWidget(restore)
        return row_widget

    def _restore(self, backup: Path, count: int) -> None:
        mods = self.ctx.settings.mods_path
        dialog = w.ConfirmDialog(
            "Restore this backup?",
            f"Every jar currently in {mods} is deleted and replaced with the "
            f"{count} jar{'' if count == 1 else 's'} from this backup.",
            confirm_text="Restore", tone="danger", parent=self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            restored = lib.restore_backup(backup, mods)
        except OSError as exc:
            self.ctx.notify(f"Restore failed: {exc}", "error")
            return
        self._refresh_minecraft_status()
        self.ctx.notify(f"Restored {restored} mod{'' if restored == 1 else 's'}.", "success")

    def _build_about(self) -> QFrame:
        card, layout = section("About")
        layout.addWidget(w.label(f"Version Mod Manager {APP_VERSION}", "Dim"))
        layout.addWidget(w.label(
            "Mod data from Modrinth. Loader metadata from Fabric Meta. "
            "Not affiliated with Mojang, Modrinth or FabricMC.", "Muted", wrap=True))

        row = QHBoxLayout()
        row.setSpacing(7)
        modrinth_btn = w.button("Modrinth", "", "external")
        modrinth_btn.clicked.connect(lambda: webbrowser.open("https://modrinth.com"))
        row.addWidget(modrinth_btn)
        fabric_btn = w.button("Fabric", "", "external")
        fabric_btn.clicked.connect(lambda: webbrowser.open("https://fabricmc.net"))
        row.addWidget(fabric_btn)
        data_btn = w.button("App data folder", "", "folder")
        data_btn.clicked.connect(lambda: paths.open_in_file_manager(paths.app_data_dir()))
        row.addWidget(data_btn)
        row.addStretch(1)
        layout.addLayout(row)
        return card

    def on_shown(self) -> None:
        self.minecraft_row.set_value(self.ctx.settings.minecraft_dir)
        self.library_row.set_value(self.ctx.settings.library_dir)
        self._refresh_minecraft_status()
        self._refresh_accounts()
        self.reload_backups()
