from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout, QLineEdit,
                             QListWidget, QListWidgetItem, QMenu, QProgressBar,
                             QStackedWidget, QVBoxLayout, QWidget)

from .. import accounts, fabric, installer, instances, launcher, paths, tasks
from ..instances import Instance
from ..library import ModEntry, ModFolder, apply_folder, plan_apply
from . import icons, theme, widgets as w
from .context import AppContext
from .instance_dialogs import ImportDialog, InstanceDialog

C = theme.C


class FolderRow(QWidget):
    def __init__(self, folder: ModFolder, parent=None):
        super().__init__(parent)
        enabled, total = folder.count()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(2)

        title = w.label(folder.name)
        title.setStyleSheet("font-size: 13px; font-weight: 600;")
        layout.addWidget(title)

        pieces = [f"{total} mod{'' if total == 1 else 's'}"]
        if enabled != total:
            pieces[0] = f"{enabled}/{total} enabled"
        if folder.game_version:
            pieces.append(folder.game_version)
        layout.addWidget(w.label("  ·  ".join(pieces), "Muted"))


class ModRow(QWidget):
    toggled = pyqtSignal(str, bool)
    removeRequested = pyqtSignal(str)

    def __init__(self, entry: ModEntry, parent=None):
        super().__init__(parent)
        self.entry = entry

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(11)

        self.toggle = w.check_box("")
        self.toggle.setChecked(entry.enabled)
        self.toggle.setToolTip("Include this mod when applying")
        self.toggle.toggled.connect(lambda state: self.toggled.emit(entry.filename, state))
        layout.addWidget(self.toggle, alignment=Qt.AlignmentFlag.AlignVCenter)

        glyph = w.icon_label(38)
        pixmap = w.rounded_pixmap(entry.info.icon_data, 38, 9)
        glyph.setPixmap(pixmap or w.letter_pixmap(entry.info.display_name, 38, 9))
        layout.addWidget(glyph)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        text_col.setContentsMargins(0, 0, 0, 0)

        title_row = QHBoxLayout()
        title_row.setSpacing(7)
        title = w.label(entry.info.display_name, "ModTitle")
        title_row.addWidget(title)
        if entry.info.version:
            title_row.addWidget(w.label(entry.info.version, "Muted"))
        if entry.source and entry.source.get("platform") == "modrinth":
            title_row.addWidget(w.badge("MODRINTH", "accent"))
        if not entry.info.valid:
            unknown = w.badge("NO METADATA", "danger")
            unknown.setToolTip("This jar has no fabric.mod.json - it may not be a Fabric mod.")
            title_row.addWidget(unknown)
        title_row.addStretch(1)
        text_col.addLayout(title_row)

        subtitle = entry.info.description or entry.filename
        detail = w.label(subtitle, "Muted")
        detail.setMaximumWidth(620)
        metrics = detail.fontMetrics()
        detail.setText(metrics.elidedText(subtitle, Qt.TextElideMode.ElideRight, 620))
        detail.setToolTip(f"{entry.filename}\n{entry.info.description}".strip())
        text_col.addWidget(detail)

        layout.addLayout(text_col, 1)

        remove = w.icon_button("trash", "Delete this mod from the folder", C["text_muted"], 15)
        remove.clicked.connect(lambda: self.removeRequested.emit(entry.filename))
        layout.addWidget(remove, alignment=Qt.AlignmentFlag.AlignVCenter)

        if not entry.enabled:
            self.setStyleSheet("QLabel { color: %s; }" % C["text_muted"])


class NewFolderDialog(QDialog):
    def __init__(self, parent=None, suggested: str = ""):
        super().__init__(parent)
        self.setWindowTitle("New version folder")
        self.setModal(True)
        self.setMinimumWidth(400)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)

        head = w.label("New version folder")
        head.setStyleSheet("font-size: 16px; font-weight: 700;")
        layout.addWidget(head)
        layout.addWidget(w.label(
            "Each folder holds the mods for one Minecraft version. "
            "Naming it after the version keeps things tidy.", "Muted", wrap=True))

        layout.addWidget(w.label("FOLDER NAME", "SectionTitle"))
        self.name_input = QLineEdit(suggested)
        self.name_input.setPlaceholderText("e.g. 1.21.1")
        layout.addWidget(self.name_input)

        layout.addWidget(w.label("MINECRAFT VERSION", "SectionTitle"))
        self.version_combo = QComboBox()
        self.version_combo.setEditable(True)
        self.version_combo.addItem(suggested)
        self.version_combo.setCurrentText(suggested)
        layout.addWidget(self.version_combo)

        row = QHBoxLayout()
        row.addStretch(1)
        cancel = w.button("Cancel")
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        create = w.button("Create folder", "primary")
        create.setDefault(True)
        create.clicked.connect(self.accept)
        row.addWidget(create)
        layout.addLayout(row)

        self.name_input.textChanged.connect(self._sync_version)
        tasks.run_task(fabric.game_versions, True, on_done=self._fill_versions, on_error=lambda _: None)

    def _sync_version(self, text: str) -> None:
        if not self.version_combo.currentText() or self.version_combo.currentText() in text:
            self.version_combo.setCurrentText(text.strip())

    def _fill_versions(self, versions: list) -> None:
        current = self.version_combo.currentText()
        self.version_combo.clear()
        self.version_combo.addItems([v["version"] for v in versions])
        self.version_combo.setCurrentText(current)

    @property
    def folder_name(self) -> str:
        return self.name_input.text().strip() or self.version_combo.currentText().strip()

    @property
    def game_version(self) -> str:
        return self.version_combo.currentText().strip()


class LibraryPage(QWidget):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self._folder: ModFolder | None = None
        self._filter = ""
        self._busy = False
        self._games: dict[str, launcher.RunningGame] = {}
        self.setAcceptDrops(True)

        self._game_timer = QTimer(self)
        self._game_timer.setInterval(1000)
        self._game_timer.timeout.connect(self._poll_games)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_sidebar())
        root.addWidget(w.divider(vertical=True))
        root.addWidget(self._build_detail(), 1)

        ctx.foldersChanged.connect(self.reload_folders)
        ctx.selectionChanged.connect(lambda _: self.reload_folders())
        ctx.folderContentChanged.connect(self.reload_mods)
        ctx.settingsChanged.connect(self.reload_folders)

    def _build_sidebar(self) -> QWidget:
        panel = QWidget()
        panel.setFixedWidth(258)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 16, 10, 14)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(4)
        header.addWidget(w.label("VERSION FOLDERS", "SectionTitle"))
        header.addStretch(1)
        add = w.icon_button("plus", "New version folder", C["text_dim"])
        add.clicked.connect(self.create_folder)
        header.addWidget(add)
        layout.addLayout(header)

        self.folder_list = QListWidget()
        self.folder_list.setObjectName("FolderList")
        self.folder_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.folder_list.customContextMenuRequested.connect(self._folder_menu)
        self.folder_list.currentItemChanged.connect(self._folder_selected)
        self.folder_list.setStyleSheet(f"""
            QListWidget::item:selected {{ background: {C['accent_soft']}; }}
            QListWidget::item:hover    {{ background: {C['surface_hover']}; }}
        """)
        layout.addWidget(self.folder_list, 1)

        self.folder_empty = w.label(
            "No folders yet.\nCreate one to start collecting mods.", "Muted", wrap=True)
        self.folder_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.folder_empty)

        new_btn = w.button("New folder", "", "plus")
        new_btn.clicked.connect(self.create_folder)
        layout.addWidget(new_btn)
        return panel

    def _build_detail(self) -> QWidget:
        self.detail_stack = QStackedWidget()

        placeholder = QWidget()
        placeholder_layout = QVBoxLayout(placeholder)
        placeholder_layout.setContentsMargins(22, 18, 22, 18)
        empty = w.EmptyState(
            "layers", "No version folder yet",
            "Version folders keep each Minecraft version's mods separate. "
            "Create one, fill it with mods, then apply it to Minecraft in one click.")
        create = w.button("Create your first folder", "primary", "plus")
        create.clicked.connect(self.create_folder)
        empty.add_action(create)
        placeholder_layout.addWidget(empty)
        self.detail_stack.addWidget(placeholder)

        self.detail_stack.addWidget(self._build_folder_detail())
        return self.detail_stack

    def _build_folder_detail(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(14)

        title_row = QHBoxLayout()
        title_row.setSpacing(10)
        self.title = w.label("No folder selected", "PageTitle")
        title_row.addWidget(self.title)
        self.version_badge = w.badge("", "accent")
        self.version_badge.hide()
        title_row.addWidget(self.version_badge, alignment=Qt.AlignmentFlag.AlignVCenter)
        title_row.addStretch(1)

        self.apply_btn = w.button("Apply to Minecraft", "", "apply",
                                  "Copy these mods into .minecraft/mods instead of playing "
                                  "this folder as its own instance")
        self.apply_btn.clicked.connect(self.apply_to_minecraft)
        title_row.addWidget(self.apply_btn)

        self.play_btn = w.button("Play", "primary", "play")
        self.play_btn.clicked.connect(self._play_clicked)
        title_row.addWidget(self.play_btn)
        self.play_menu_btn = w.button("", "", "chevron-down", "More ways to play")
        self.play_menu_btn.setFixedWidth(38)
        self.play_menu_btn.clicked.connect(self._play_menu)
        title_row.addWidget(self.play_menu_btn)
        layout.addLayout(title_row)

        self.subtitle = w.label("", "PageSubtitle")
        layout.addWidget(self.subtitle)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.search = w.SearchInput("Filter mods...", delay=140)
        self.search.setMaximumWidth(300)
        self.search.searchChanged.connect(self._apply_filter)
        toolbar.addWidget(self.search)
        toolbar.addStretch(1)

        browse_btn = w.button("Get mods", "", "search", "Find mods on Modrinth for this folder")
        browse_btn.clicked.connect(lambda: self.ctx.navigate.emit("browse"))
        toolbar.addWidget(browse_btn)

        self.update_btn = w.button("Check updates", "", "refresh")
        self.update_btn.clicked.connect(self.check_updates)
        toolbar.addWidget(self.update_btn)

        add_btn = w.button("Add jars", "", "plus", "Copy .jar files into this folder")
        add_btn.clicked.connect(self.add_jars)
        toolbar.addWidget(add_btn)

        open_btn = w.button("Open folder", "", "folder")
        open_btn.clicked.connect(self.open_folder)
        toolbar.addWidget(open_btn)

        more_btn = w.button("", "", "settings", "Folder options")
        more_btn.setFixedWidth(38)
        more_btn.clicked.connect(lambda: self._folder_options_menu(more_btn))
        toolbar.addWidget(more_btn)
        layout.addLayout(toolbar)

        bulk = QHBoxLayout()
        bulk.setSpacing(10)
        self.select_all = w.check_box("Enable all")
        self.select_all.setTristate(True)
        self.select_all.clicked.connect(self._toggle_all)
        bulk.addWidget(self.select_all)
        self.count_label = w.label("", "Muted")
        bulk.addWidget(self.count_label)
        bulk.addStretch(1)
        layout.addLayout(bulk)

        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.hide()
        layout.addWidget(self.progress)
        self.progress_label = w.label("", "Muted")
        self.progress_label.hide()
        layout.addWidget(self.progress_label)

        self.mod_list = QListWidget()
        self.mod_list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.mod_list.setStyleSheet(f"""
            QListWidget::item {{ background: {C['surface']}; border: 1px solid {C['border']};
                                 border-radius: 9px; margin: 0 0 6px 0; }}
            QListWidget::item:hover {{ border-color: {C['border_strong']}; }}
        """)
        layout.addWidget(self.mod_list, 1)

        self.mod_empty = w.EmptyState(
            "box", "Nothing here yet",
            "Drop .jar files onto this window, use “Add jars”, or grab mods from Modrinth.")
        get_mods = w.button("Browse Modrinth", "primary", "search")
        get_mods.clicked.connect(lambda: self.ctx.navigate.emit("browse"))
        self.mod_empty.add_action(get_mods)
        layout.addWidget(self.mod_empty, 1)
        self.mod_empty.hide()

        return panel

    def reload_folders(self) -> None:
        self.ctx.ensure_selection()
        folders = self.ctx.library.folders()

        self.folder_list.blockSignals(True)
        self.folder_list.clear()
        for folder in folders:
            item = QListWidgetItem()
            row = FolderRow(folder)
            item.setSizeHint(QSize(0, row.sizeHint().height()))
            item.setData(Qt.ItemDataRole.UserRole, folder.name)
            self.folder_list.addItem(item)
            self.folder_list.setItemWidget(item, row)
            if folder.name == self.ctx.selected_name:
                self.folder_list.setCurrentItem(item)
        self.folder_list.blockSignals(False)

        has_folders = bool(folders)
        self.folder_list.setVisible(has_folders)
        self.folder_empty.setVisible(not has_folders)
        self.reload_mods()

    def reload_mods(self) -> None:
        self._folder = self.ctx.selected
        folder = self._folder

        if folder is None:
            self.detail_stack.setCurrentIndex(0)
            self.mod_list.clear()
            self._set_actions_enabled(False)
            return

        self.detail_stack.setCurrentIndex(1)
        self._set_actions_enabled(True)
        self.title.setText(folder.name)
        if folder.game_version:
            self.version_badge.setText(f"MINECRAFT {folder.game_version}")
            self.version_badge.show()
        else:
            self.version_badge.hide()
        self.subtitle.setText(w.elide_path(folder.path))
        self.subtitle.setToolTip(str(folder.path))

        entries = folder.mods()
        visible = [e for e in entries if self._matches(e)]

        self.mod_list.clear()
        for entry in visible:
            item = QListWidgetItem()
            row = ModRow(entry)
            row.toggled.connect(self._set_mod_enabled)
            row.removeRequested.connect(self.remove_mod)
            item.setSizeHint(QSize(0, max(row.sizeHint().height(), 58)))
            self.mod_list.addItem(item)
            self.mod_list.setItemWidget(item, row)

        enabled, total = folder.count()
        self.count_label.setText(
            f"{enabled} of {total} enabled"
            + (f"  ·  showing {len(visible)}" if self._filter else "")
        )

        self.select_all.blockSignals(True)
        if total and enabled == total:
            self.select_all.setCheckState(Qt.CheckState.Checked)
        elif enabled == 0:
            self.select_all.setCheckState(Qt.CheckState.Unchecked)
        else:
            self.select_all.setCheckState(Qt.CheckState.PartiallyChecked)
        self.select_all.blockSignals(False)

        show_empty = not entries
        self.mod_empty.setVisible(show_empty)
        self.mod_list.setVisible(not show_empty)

    def _matches(self, entry: ModEntry) -> bool:
        if not self._filter:
            return True
        needle = self._filter.lower()
        return (needle in entry.info.display_name.lower()
                or needle in entry.filename.lower()
                or needle in entry.info.description.lower())

    def _apply_filter(self, text: str) -> None:
        self._filter = text
        self.reload_mods()

    def _set_actions_enabled(self, enabled: bool) -> None:
        for widget in (self.apply_btn, self.update_btn, self.search, self.select_all,
                       self.play_btn, self.play_menu_btn):
            widget.setEnabled(enabled and not self._busy)
        running = self._folder is not None and self._folder.name in self._games
        if not self._busy:
            self.play_btn.setText("Stop" if running else "Play")
            self.play_btn.setIcon(icons.icon("stop" if running else "play", "#0b1020", 16))

    def create_folder(self) -> None:
        dialog = NewFolderDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        name = dialog.folder_name
        if not name:
            self.ctx.notify("Give the folder a name first.", "error")
            return
        try:
            folder = self.ctx.library.create(name, dialog.game_version)
        except (FileExistsError, OSError) as exc:
            self.ctx.notify(str(exc), "error")
            return
        self.ctx.select(folder.name)
        self.ctx.foldersChanged.emit()
        self.ctx.notify(f'Created "{folder.name}".', "success")

    def _folder_selected(self, current: QListWidgetItem | None, _previous=None) -> None:
        if current is None:
            return
        name = current.data(Qt.ItemDataRole.UserRole)
        if name and name != self.ctx.selected_name:
            self.ctx.select(name)

    def _folder_menu(self, point) -> None:
        item = self.folder_list.itemAt(point)
        if item is None:
            return
        name = item.data(Qt.ItemDataRole.UserRole)
        folder = self.ctx.library.get(name)
        if folder is None:
            return
        menu = self._build_folder_menu(folder)
        menu.exec(self.folder_list.mapToGlobal(point))

    def _folder_options_menu(self, anchor) -> None:
        if self._folder is None:
            return
        menu = self._build_folder_menu(self._folder)
        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def _build_folder_menu(self, folder: ModFolder) -> QMenu:
        menu = QMenu(self)
        menu.addAction(icons.icon("folder", C["text_dim"], 15), "Open in Explorer",
                       lambda: paths.open_in_file_manager(folder.path))
        menu.addAction(icons.icon("edit", C["text_dim"], 15), "Rename...",
                       lambda: self._rename_folder(folder))
        menu.addAction(icons.icon("copy", C["text_dim"], 15), "Duplicate",
                       lambda: self._duplicate_folder(folder))
        menu.addSeparator()
        menu.addAction(icons.icon("settings", C["text_dim"], 15), "Instance settings...",
                       lambda: self._instance_settings(folder))
        menu.addAction(icons.icon("edit", C["text_dim"], 15), "Set Minecraft version...",
                       lambda: self._set_game_version(folder))
        menu.addAction(icons.icon("download", C["text_dim"], 15), "Copy from .minecraft...",
                       lambda: self._import_into(folder))
        menu.addAction(icons.icon("folder", C["text_dim"], 15), "Open game folder",
                       lambda: self._open_game_folder(folder))
        menu.addSeparator()
        menu.addAction(icons.icon("trash", C["danger"], 15), "Delete folder",
                       lambda: self._delete_folder(folder))
        return menu

    def _rename_folder(self, folder: ModFolder) -> None:
        dialog = NewFolderDialog(self, folder.name)
        dialog.setWindowTitle("Rename folder")
        dialog.version_combo.setCurrentText(folder.game_version)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            renamed = self.ctx.library.rename(folder, dialog.folder_name)
        except (FileExistsError, OSError) as exc:
            self.ctx.notify(str(exc), "error")
            return
        renamed.game_version = dialog.game_version
        self.ctx.select(renamed.name)
        self.ctx.foldersChanged.emit()

    def _duplicate_folder(self, folder: ModFolder) -> None:
        if self._busy:
            self.ctx.notify("Wait for the current task to finish first.", "error")
            return

        def done(copy) -> None:
            self._set_busy(False)
            self.ctx.select(copy.name)
            self.ctx.foldersChanged.emit()
            self.ctx.notify(f'Duplicated to "{copy.name}".', "success")

        self._set_busy(True)
        self._on_progress(0, 0, f"Duplicating {folder.name}...")
        tasks.run_task(instances.duplicate, self.ctx.library, folder, f"{folder.name} copy",
                       on_done=done, on_error=self._task_failed)

    def _set_game_version(self, folder: ModFolder) -> None:
        dialog = NewFolderDialog(self, folder.name)
        dialog.setWindowTitle("Minecraft version")
        dialog.name_input.hide()
        dialog.version_combo.setCurrentText(folder.game_version)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            folder.game_version = dialog.game_version
            self.ctx.foldersChanged.emit()

    def _delete_folder(self, folder: ModFolder) -> None:
        if folder.name in self._games:
            self.ctx.notify(f"{folder.name} is running. Close the game first.", "error")
            return
        _, total = folder.count()
        instance = Instance(folder)
        worlds = instance.worlds()
        message = (f"This permanently deletes the folder and its {total} mod file"
                   f"{'' if total == 1 else 's'}. Your .minecraft folder is untouched.")
        if worlds:
            message += (f"\n\nIt also deletes {len(worlds)} world"
                        f"{'' if len(worlds) == 1 else 's'} saved in this instance:")
        dialog = w.ConfirmDialog(
            f'Delete "{folder.name}"?', message, details=worlds,
            confirm_text="Delete folder", tone="danger", parent=self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self.ctx.library.delete(folder)
        except OSError as exc:
            self.ctx.notify(f"Could not delete: {exc}", "error")
            return
        self._forget_launcher_profile(instance)
        self.ctx.select("")
        self.ctx.foldersChanged.emit()
        self.ctx.notify(f'Deleted "{folder.name}".', "success")

    def open_folder(self) -> None:
        if self._folder is not None:
            paths.open_in_file_manager(self._folder.path)

    def _set_mod_enabled(self, filename: str, enabled: bool) -> None:
        if self._folder is None:
            return
        self._folder.set_enabled(filename, enabled)
        self.reload_mods()
        self._refresh_folder_row()

    def _toggle_all(self) -> None:
        if self._folder is None:
            return
        enabled, total = self._folder.count()
        self._folder.set_all_enabled(enabled != total)
        self.reload_mods()
        self._refresh_folder_row()

    def remove_mod(self, filename: str) -> None:
        if self._folder is None:
            return
        dialog = w.ConfirmDialog(
            "Delete mod?", f"{filename} will be deleted from this folder.",
            confirm_text="Delete", tone="danger", parent=self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self._folder.remove_mod(filename)
        except OSError as exc:
            self.ctx.notify(f"Could not delete: {exc}", "error")
            return
        self.reload_mods()
        self._refresh_folder_row()

    def add_jars(self) -> None:
        if self._folder is None:
            self.ctx.notify("Select a version folder first.", "error")
            return
        files, _ = QFileDialog.getOpenFileNames(
            self, "Add mod jars", str(Path.home()), "Minecraft mods (*.jar)")
        self._import_files([Path(f) for f in files])

    def _import_files(self, files: list[Path]) -> None:
        if self._folder is None or not files:
            return
        jars = [f for f in files if f.suffix.lower() == ".jar" and f.is_file()]
        if not jars:
            self.ctx.notify("No .jar files found in that drop.", "error")
            return
        added = 0
        for jar in jars:
            try:
                self._folder.import_jar(jar)
                added += 1
            except OSError as exc:
                self.ctx.notify(f"Could not copy {jar.name}: {exc}", "error")
        if added:
            self.reload_mods()
            self._refresh_folder_row()
            self.ctx.notify(f"Added {added} mod{'' if added == 1 else 's'}.", "success")

    def _refresh_folder_row(self) -> None:
        for index in range(self.folder_list.count()):
            item = self.folder_list.item(index)
            if item.data(Qt.ItemDataRole.UserRole) != self.ctx.selected_name:
                continue
            folder = self.ctx.library.get(self.ctx.selected_name)
            if folder is None:
                return
            row = FolderRow(folder)
            item.setSizeHint(QSize(0, row.sizeHint().height()))
            self.folder_list.setItemWidget(item, row)
            return

    def _instance_settings(self, folder: ModFolder) -> None:
        instance = Instance(folder)
        if InstanceDialog(instance, self).exec() != QDialog.DialogCode.Accepted:
            return
        try:
            instance.save()
        except OSError as exc:
            self.ctx.notify(f"Could not save: {exc}", "error")
            return
        self.ctx.notify("Instance settings saved.", "success")

    def _open_game_folder(self, folder: ModFolder) -> None:
        instance = Instance(folder)
        # opening it would create it and skip the first launch dialog
        if instance.is_new:
            self.ctx.notify("This folder hasn't been played yet, so it has no game folder.")
        else:
            paths.open_in_file_manager(instance.game_dir)

    def _import_into(self, folder: ModFolder) -> None:
        if self._busy or folder.name in self._games:
            self.ctx.notify("Close the game and let the current task finish first.", "error")
            return
        instance = Instance(folder)
        dialog = ImportDialog(instance, False, self)
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.chosen:
            return
        self._set_busy(True)
        self._on_progress(0, 0, "Copying from .minecraft...")
        tasks.run_task(instances.import_from, self.ctx.settings.minecraft_path,
                       instance.game_dir, dialog.chosen, on_done=self._import_done,
                       on_error=self._task_failed, on_progress=self._on_progress)

    def _import_done(self, result) -> None:
        copied, skipped = result
        self._set_busy(False)
        message = f"Copied {copied} file{'' if copied == 1 else 's'} from .minecraft."
        if skipped:
            message += (f"\nSkipped {len(skipped)} (already there or in use): "
                        + ", ".join(skipped[:3]) + ("..." if len(skipped) > 3 else ""))
        self.ctx.notify(message, "info" if skipped else "success")

    def _forget_launcher_profile(self, instance: Instance) -> None:
        try:
            if not launcher.launcher_is_running():
                fabric.remove_launcher_profile(
                    self.ctx.settings.minecraft_path, launcher.profile_key(instance))
        except (OSError, RuntimeError):
            pass

    def _account(self) -> accounts.Account | None:
        settings = self.ctx.settings
        return accounts.pick(accounts.load_accounts(settings.minecraft_path), settings.account)

    def _play_clicked(self) -> None:
        if self._folder is None:
            return
        if self._folder.name in self._games:
            self._stop_game(self._folder.name)
            return
        account = self._account()
        if account is not None and account.online:
            self.play("direct")
        else:
            self.play("direct" if self.ctx.settings.play_mode == "offline" else "launcher")

    def _play_menu(self) -> None:
        folder = self._folder
        if folder is None:
            return
        account = self._account()
        menu = QMenu(self)
        if account is not None and account.online:
            menu.addAction(icons.icon("play", C["text_dim"], 15), f"Play as {account.name}",
                           lambda: self.play("direct"))
        menu.addAction(icons.icon("external", C["text_dim"], 15),
                       "Play through the Minecraft Launcher", lambda: self.play("launcher"))
        if account is not None and not account.online:
            menu.addAction(icons.icon("play", C["text_dim"], 15),
                           "Play offline (single-player only)", lambda: self.play("direct"))
        menu.addSeparator()
        menu.addAction(icons.icon("settings", C["text_dim"], 15), "Instance settings...",
                       lambda: self._instance_settings(folder))
        menu.addAction(icons.icon("folder", C["text_dim"], 15), "Open game folder",
                       lambda: self._open_game_folder(folder))
        menu.exec(self.play_menu_btn.mapToGlobal(self.play_menu_btn.rect().bottomLeft()))

    def play(self, how: str) -> None:
        folder = self._folder
        if folder is None or self._busy:
            return
        if folder.name in self._games:
            self.ctx.notify(f"{folder.name} is already running.", "error")
            return
        minecraft_dir = self.ctx.settings.minecraft_path
        if not paths.looks_like_minecraft_dir(minecraft_dir):
            self.ctx.notify(f"{minecraft_dir} doesn't look like a Minecraft folder. "
                            "Set it in Settings.", "error")
            self.ctx.navigate.emit("settings")
            return
        if not folder.game_version:
            self._set_game_version(folder)
            return
        account = self._account()
        if how == "direct" and account is None:
            self.ctx.notify("No Minecraft account found. Sign in to the official Minecraft "
                            "Launcher once, then try again.", "error")
            return

        instance = Instance(folder)
        wanted: list[str] = []
        if instance.is_new:
            dialog = ImportDialog(instance, True, self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            wanted = dialog.chosen

        def work(progress=None):
            if wanted:
                progress(0, 0, "Copying from .minecraft...")
                instances.import_from(minecraft_dir, instance.game_dir, wanted, progress)
            if how == "launcher":
                return launcher.hand_off(minecraft_dir, instance, progress)
            return launcher.start(minecraft_dir, instance, account, progress)

        self._set_busy(True)
        done = self._handed_off if how == "launcher" else (
            lambda game: self._game_started(instance.name, game))
        tasks.run_task(work, on_done=done, on_error=self._task_failed,
                       on_progress=self._on_progress)

    def _handed_off(self, name: str) -> None:
        self._set_busy(False)
        self.ctx.notify(f'Opening the Minecraft Launcher. Choose "{name}" in the version list '
                        "and press Play there.", "success")

    def _game_started(self, name: str, game) -> None:
        self._games[name] = game
        self._game_timer.start()
        self._set_busy(False)
        self.ctx.notify(f"Starting {name}. The window can take a moment to appear.", "success")

    def _stop_game(self, name: str) -> None:
        dialog = w.ConfirmDialog(
            f"Force {name} to close?",
            "The game won't get to save, so recent changes to an open world can be lost. "
            "Quitting from inside the game is safer.",
            confirm_text="Force close", tone="danger", parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted and name in self._games:
            self._games[name].stop()

    def _poll_games(self) -> None:
        ended = [(name, game) for name, game in self._games.items()
                 if game.exit_code() is not None]
        for name, _ in ended:
            del self._games[name]
        if not self._games:
            self._game_timer.stop()
        if ended:
            self._set_actions_enabled(self._folder is not None)
        for name, game in ended:
            if game.exit_code() != 0 and not game.stopped:
                self._show_crash(name, game)

    def _show_crash(self, name: str, game) -> None:
        log = game.failure_log()
        details = []
        if log is not None:
            try:
                lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
                details = [line[:110] for line in lines if line.strip()]
                details = details[:8] if log.parent.name == "crash-reports" else details[-8:]
            except OSError:
                pass
        dialog = w.ConfirmDialog(
            f"{name} crashed", f"Minecraft closed unexpectedly (exit code {game.exit_code()}).",
            details=details, confirm_text="Open log folder", parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            paths.open_in_file_manager(log.parent if log else game.game_dir)

    def apply_to_minecraft(self) -> None:
        folder = self._folder
        if folder is None:
            return
        settings = self.ctx.settings
        if not paths.looks_like_minecraft_dir(settings.minecraft_path):
            self.ctx.notify(
                f"{settings.minecraft_path} doesn't look like a Minecraft folder. "
                "Set it in Settings.", "error")
            self.ctx.navigate.emit("settings")
            return

        mode = settings.apply_mode
        plan = plan_apply(folder, settings.mods_path, mode)
        if plan.is_noop:
            self.ctx.notify("Minecraft already matches this folder.", "success")
            return

        if settings.confirm_apply:
            details = [f"+ {name}" for name in plan.to_copy[:10]]
            details += [f"- {name}" for name in plan.to_remove[:10]]
            summary = []
            if plan.to_copy:
                summary.append(f"copy {len(plan.to_copy)}")
            if plan.to_remove:
                summary.append(f"remove {len(plan.to_remove)}")
            backup_note = (" A backup of the current mods folder is saved first."
                           if settings.backup_before_apply else
                           " Backups are turned off, so removals are permanent.")
            dialog = w.ConfirmDialog(
                "Apply to Minecraft",
                f"This will {' and '.join(summary)} file(s) in\n{settings.mods_path}."
                + backup_note,
                details=details, confirm_text="Apply", parent=self,
            )
            dialog.add_remember_option("Don't ask again")
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            if dialog.remembered:
                settings.confirm_apply = False
                self.ctx.save_settings()

        self._set_busy(True, "Applying...")
        tasks.run_task(
            apply_folder, folder, settings.mods_path,
            mode=mode, backup=settings.backup_before_apply, keep=settings.backups_keep,
            on_done=self._apply_done, on_error=self._apply_failed,
            on_progress=self._on_progress,
        )

    def _apply_done(self, result) -> None:
        self._set_busy(False)
        bits = []
        if result.copied:
            bits.append(f"{result.copied} copied")
        if result.removed:
            bits.append(f"{result.removed} removed")
        if result.unchanged:
            bits.append(f"{result.unchanged} unchanged")
        message = "Applied to Minecraft - " + ", ".join(bits or ["nothing to do"]) + "."
        if result.backup:
            message += f"\nBackup: {result.backup.name}"
        self.ctx.notify(message, "success")

    def _apply_failed(self, message: str) -> None:
        self._set_busy(False)
        self.ctx.notify(f"Apply failed: {message}", "error")

    def _task_failed(self, message: str) -> None:
        self._set_busy(False)
        self.ctx.notify(message, "error")

    def _on_progress(self, current: int, total: int, message: str) -> None:
        self.progress.setMaximum(total)
        self.progress.setValue(current)
        self.progress_label.setText(message)

    def _set_busy(self, busy: bool, label: str = "") -> None:
        self._busy = busy
        self.progress.setVisible(busy)
        self.progress_label.setVisible(busy)
        if busy:
            self.progress.setValue(0)
            self.progress_label.setText("")
        self.apply_btn.setText(label or "Apply to Minecraft")
        self._set_actions_enabled(self._folder is not None)

    def check_updates(self) -> None:
        folder = self._folder
        if folder is None:
            return
        game_version = folder.game_version
        if not game_version:
            self.ctx.notify(
                "Set this folder's Minecraft version first (folder options).", "error")
            return
        self.update_btn.setEnabled(False)
        self.update_btn.setText("Checking...")
        tasks.run_task(
            installer.check_updates, folder, game_version,
            on_done=self._updates_found, on_error=self._updates_failed,
        )

    def _reset_update_button(self) -> None:
        self.update_btn.setEnabled(True)
        self.update_btn.setText("Check updates")

    def _updates_failed(self, message: str) -> None:
        self._reset_update_button()
        self.ctx.notify(f"Update check failed: {message}", "error")

    def _updates_found(self, updates: list) -> None:
        self._reset_update_button()
        if not updates:
            self.ctx.notify("All Modrinth mods are up to date.", "success")
            return
        details = [f"{u['title']}: {u['current']} -> {u['latest']}" for u in updates]
        dialog = w.ConfirmDialog(
            f"{len(updates)} update{'' if len(updates) == 1 else 's'} available",
            "Download the newer builds into this folder? The old jars are replaced.",
            details=details, confirm_text="Update all", parent=self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._run_updates(updates)

    def _run_updates(self, updates: list) -> None:
        folder = self._folder
        if folder is None:
            return
        self._set_busy(True, "Updating...")

        def work(progress=None):
            done = 0
            for index, update in enumerate(updates, start=1):
                if progress:
                    progress(index, len(updates), update["title"])
                report = installer.install_version(
                    folder, update["version_data"], folder.game_version,
                    with_dependencies=False)
                done += report.total
            return done

        tasks.run_task(
            work,
            on_done=self._updates_done, on_error=self._apply_failed,
            on_progress=self._on_progress,
        )

    def _updates_done(self, count: int) -> None:
        self._set_busy(False)
        self.reload_mods()
        self._refresh_folder_row()
        self.ctx.notify(f"Updated {count} mod{'' if count == 1 else 's'}.", "success")

    def dragEnterEvent(self, event):  # noqa: N802
        if self._folder is not None and event.mimeData().hasUrls():
            if any(u.toLocalFile().lower().endswith(".jar") for u in event.mimeData().urls()):
                event.acceptProposedAction()

    def dragMoveEvent(self, event):  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):  # noqa: N802
        files = [Path(u.toLocalFile()) for u in event.mimeData().urls()]
        self._import_files(files)
        event.acceptProposedAction()
