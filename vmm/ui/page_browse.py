"""Browse page - search Modrinth and install straight into a version folder."""

from __future__ import annotations

import webbrowser

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtWidgets import (QComboBox, QDialog, QFrame, QHBoxLayout, QListWidget,
                             QListWidgetItem, QMenu, QProgressBar, QVBoxLayout, QWidget)

from .. import fabric, installer, modrinth, tasks
from ..library import ModFolder
from . import icons, theme, widgets as w
from .context import AppContext

C = theme.C

PAGE_SIZE = 20


def format_count(value: int) -> str:
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}M".replace(".0M", "M")
    if value >= 1_000:
        return f"{value / 1_000:.1f}k".replace(".0k", "k")
    return str(value)


# ---------------------------------------------------------------------------
# Version picker
# ---------------------------------------------------------------------------

class VersionPickerDialog(QDialog):
    def __init__(self, title: str, versions: list[dict], parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Choose a version - {title}")
        self.setModal(True)
        self.setMinimumSize(520, 440)
        self.selected: dict | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(12)

        head = w.label(f"Versions of {title}")
        head.setStyleSheet("font-size: 16px; font-weight: 700;")
        layout.addWidget(head)
        layout.addWidget(w.label(
            "Newest first. Required dependencies are installed alongside.", "Muted"))

        self.list = QListWidget()
        self.list.setStyleSheet(f"""
            QListWidget::item {{ background: {C['surface']}; border: 1px solid {C['border']};
                                 border-radius: 8px; margin: 0 0 5px 0; }}
            QListWidget::item:selected {{ border-color: {C['accent']}; background: {C['accent_soft']}; }}
        """)
        for data in versions:
            item = QListWidgetItem()
            row = self._build_row(data)
            item.setSizeHint(QSize(0, max(row.sizeHint().height(), 52)))
            item.setData(Qt.ItemDataRole.UserRole, data)
            self.list.addItem(item)
            self.list.setItemWidget(item, row)
        if versions:
            self.list.setCurrentRow(0)
        self.list.itemDoubleClicked.connect(lambda _: self.accept())
        layout.addWidget(self.list, 1)

        row = QHBoxLayout()
        row.addStretch(1)
        cancel = w.button("Cancel")
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        install = w.button("Install", "primary", "download")
        install.setDefault(True)
        install.clicked.connect(self.accept)
        row.addWidget(install)
        layout.addLayout(row)

    def _build_row(self, data: dict) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(11, 8, 11, 8)
        layout.setSpacing(3)

        top = QHBoxLayout()
        top.setSpacing(7)
        name = w.label(data.get("name") or data.get("version_number", "?"), "ModTitle")
        top.addWidget(name)
        release_type = (data.get("version_type") or "release").upper()
        tone = {"RELEASE": "success", "BETA": "default", "ALPHA": "danger"}.get(release_type, "default")
        top.addWidget(w.badge(release_type, tone))
        top.addStretch(1)
        top.addWidget(w.label(format_count(data.get("downloads", 0)) + " downloads", "Muted"))
        layout.addLayout(top)

        versions = ", ".join(data.get("game_versions", [])[:6])
        loaders = ", ".join(data.get("loaders", []))
        layout.addWidget(w.label(f"{data.get('version_number', '')}  ·  {loaders}  ·  {versions}", "Muted"))
        return widget

    def accept(self) -> None:
        item = self.list.currentItem()
        if item is not None:
            self.selected = item.data(Qt.ItemDataRole.UserRole)
        super().accept()


# ---------------------------------------------------------------------------
# Project card
# ---------------------------------------------------------------------------

class ProjectCard(QFrame):
    installRequested = pyqtSignal(dict)
    chooseRequested = pyqtSignal(dict)

    def __init__(self, hit: dict, installed: bool, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.hit = hit

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(13)

        self.glyph = w.icon_label(52)
        self.glyph.setPixmap(w.letter_pixmap(hit.get("title", "?"), 52, 11))
        layout.addWidget(self.glyph, alignment=Qt.AlignmentFlag.AlignTop)

        column = QVBoxLayout()
        column.setSpacing(4)

        title_row = QHBoxLayout()
        title_row.setSpacing(7)
        title = w.label(hit.get("title", "Unknown"))
        title.setStyleSheet("font-size: 14px; font-weight: 700;")
        title_row.addWidget(title)
        author = hit.get("author")
        if author:
            title_row.addWidget(w.label(f"by {author}", "Muted"))
        if installed:
            title_row.addWidget(w.badge("IN FOLDER", "success"))
        title_row.addStretch(1)
        column.addLayout(title_row)

        description = w.label(hit.get("description", ""), "Dim", wrap=True)
        description.setMaximumHeight(38)
        column.addWidget(description)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(8)
        downloads = w.label(f"↓ {format_count(hit.get('downloads', 0))}", "Muted")
        meta_row.addWidget(downloads)
        for category in (hit.get("display_categories") or hit.get("categories") or [])[:4]:
            if category in ("fabric", "quilt", "forge", "neoforge"):
                continue
            meta_row.addWidget(w.badge(category.upper()))
        meta_row.addStretch(1)
        column.addLayout(meta_row)

        layout.addLayout(column, 1)

        actions = QVBoxLayout()
        actions.setSpacing(6)
        actions.addStretch(1)
        install = w.button("Update" if installed else "Install", "primary", "download")
        install.setFixedWidth(112)
        install.clicked.connect(lambda: self.installRequested.emit(hit))
        actions.addWidget(install)

        more = w.button("More", "", "chevron-down")
        more.setFixedWidth(112)
        more.clicked.connect(lambda: self._menu(more))
        actions.addWidget(more)
        actions.addStretch(1)
        layout.addLayout(actions)

        self.install_button = install

    def _menu(self, anchor) -> None:
        menu = QMenu(self)
        menu.addAction(icons.icon("box", C["text_dim"], 15), "Choose version...",
                       lambda: self.chooseRequested.emit(self.hit))
        menu.addAction(icons.icon("external", C["text_dim"], 15), "Open on Modrinth",
                       lambda: webbrowser.open(
                           f"https://modrinth.com/mod/{self.hit.get('slug', '')}"))
        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def set_icon_data(self, data) -> None:
        pixmap = w.rounded_pixmap(data, 52, 11)
        if pixmap is not None:
            self.glyph.setPixmap(pixmap)


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------

class BrowsePage(QWidget):
    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self._offset = 0
        self._total = 0
        self._loading = False
        self._search_token = tasks.Latest()
        self._loaded_once = False

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(13)

        title_row = QHBoxLayout()
        heading = QVBoxLayout()
        heading.setSpacing(1)
        heading.addWidget(w.label("Browse Modrinth", "PageTitle"))
        self.subtitle = w.label("", "PageSubtitle")
        heading.addWidget(self.subtitle)
        title_row.addLayout(heading)
        title_row.addStretch(1)
        root.addLayout(title_row)

        # Filters
        filters = QHBoxLayout()
        filters.setSpacing(8)
        self.search = w.SearchInput("Search mods on Modrinth...")
        self.search.searchChanged.connect(lambda _: self.run_search())
        filters.addWidget(self.search, 1)

        filters.addWidget(w.label("Install into", "Muted"))
        self.folder_combo = QComboBox()
        self.folder_combo.setMinimumWidth(150)
        self.folder_combo.currentIndexChanged.connect(self._folder_changed)
        filters.addWidget(self.folder_combo)

        filters.addWidget(w.label("For", "Muted"))
        self.version_combo = QComboBox()
        self.version_combo.setMinimumWidth(110)
        self.version_combo.currentIndexChanged.connect(lambda _: self.run_search())
        filters.addWidget(self.version_combo)

        self.sort_combo = QComboBox()
        for text, value in modrinth.SORT_OPTIONS:
            self.sort_combo.addItem(text, value)
        self.sort_combo.setCurrentIndex(1)   # downloads
        self.sort_combo.currentIndexChanged.connect(lambda _: self.run_search())
        filters.addWidget(self.sort_combo)
        root.addLayout(filters)

        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 0)
        self.progress.hide()
        root.addWidget(self.progress)

        self.status = w.label("", "Muted")
        root.addWidget(self.status)

        # Results
        self.results_host = QWidget()
        self.results = QVBoxLayout(self.results_host)
        self.results.setContentsMargins(0, 0, 6, 0)
        self.results.setSpacing(8)
        self.results.addStretch(1)
        self.scroll = w.scroll_area(self.results_host)
        root.addWidget(self.scroll, 1)

        self.more_button = w.button("Load more results")
        self.more_button.clicked.connect(self.load_more)
        self.more_button.hide()
        root.addWidget(self.more_button, alignment=Qt.AlignmentFlag.AlignCenter)

        self.empty = w.EmptyState("search", "Search for mods",
                                  "Type above to search Modrinth's fabric mods.")
        root.addWidget(self.empty, 1)

        ctx.foldersChanged.connect(self.refresh_folders)
        ctx.selectionChanged.connect(lambda _: self.refresh_folders())

    # ---- lifecycle ----------------------------------------------------
    def on_shown(self) -> None:
        self.refresh_folders()
        if not self.version_combo.count():
            tasks.run_task(fabric.game_versions, True,
                           on_done=self._fill_versions, on_error=lambda _: None)
        elif not self._loaded_once:
            self.run_search()

    def refresh_folders(self) -> None:
        folders = self.ctx.library.folders()
        current = self.ctx.selected_name

        self.folder_combo.blockSignals(True)
        self.folder_combo.clear()
        for folder in folders:
            self.folder_combo.addItem(folder.name, folder.name)
        index = self.folder_combo.findData(current)
        if index >= 0:
            self.folder_combo.setCurrentIndex(index)
        self.folder_combo.blockSignals(False)

        folder = self.ctx.selected
        if folder is None:
            self.subtitle.setText("Create a version folder first - downloads need a home.")
        else:
            self.subtitle.setText(f'Downloads go into your "{folder.name}" folder')
            self.subtitle.setToolTip(str(folder.path))
            if folder.game_version:
                self._select_version(folder.game_version)

    def _fill_versions(self, versions: list) -> None:
        current = self.version_combo.currentText()
        self.version_combo.blockSignals(True)
        self.version_combo.clear()
        self.version_combo.addItems([v["version"] for v in versions])
        self.version_combo.blockSignals(False)
        folder = self.ctx.selected
        target = current or (folder.game_version if folder else "")
        if target:
            self._select_version(target)
        elif self.version_combo.count():
            self.version_combo.setCurrentIndex(0)
        self.run_search()

    def _select_version(self, version: str) -> None:
        index = self.version_combo.findText(version)
        self.version_combo.blockSignals(True)
        if index >= 0:
            self.version_combo.setCurrentIndex(index)
        elif version:
            self.version_combo.insertItem(0, version)
            self.version_combo.setCurrentIndex(0)
        self.version_combo.blockSignals(False)

    def _folder_changed(self, _index: int) -> None:
        name = self.folder_combo.currentData()
        if name:
            self.ctx.select(name)

    # ---- search -------------------------------------------------------
    def run_search(self) -> None:
        self._offset = 0
        self._clear_results()
        self._fetch()

    def load_more(self) -> None:
        self._offset += PAGE_SIZE
        self._fetch()

    def _fetch(self) -> None:
        token = self._search_token.next()
        self._set_loading(True)
        self.empty.hide()

        query = self.search.text().strip()
        game_version = self.version_combo.currentText().strip()
        index = self.sort_combo.currentData() or "relevance"
        if not query and index == "relevance":
            index = "downloads"

        def done(payload):
            if self._search_token.is_current(token):
                self._render(payload)

        def failed(message):
            if self._search_token.is_current(token):
                self._set_loading(False)
                self.status.setText(f"Search failed: {message}")

        tasks.run_task(
            modrinth.search,
            query=query, game_version=game_version, loader="fabric",
            index=index, offset=self._offset, limit=PAGE_SIZE,
            on_done=done, on_error=failed,
        )

    def _clear_results(self) -> None:
        while self.results.count() > 1:
            item = self.results.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _render(self, payload: dict) -> None:
        self._set_loading(False)
        self._loaded_once = True
        hits = payload.get("hits", [])
        self._total = payload.get("total_hits", 0)

        folder = self.ctx.selected
        installed_projects = set()
        if folder is not None:
            installed_projects = {
                source.get("project_id")
                for source in folder.meta.get("sources", {}).values()
            }

        for hit in hits:
            card = ProjectCard(hit, hit.get("project_id") in installed_projects)
            card.installRequested.connect(self.install_latest)
            card.chooseRequested.connect(self.choose_version)
            self.results.insertWidget(self.results.count() - 1, card)
            icon_url = hit.get("icon_url")
            if icon_url:
                tasks.run_task(modrinth.fetch_icon, icon_url,
                               on_done=card.set_icon_data, on_error=lambda _: None)

        shown = self._offset + len(hits)
        if self._total:
            self.status.setText(f"Showing {shown} of {self._total} results")
        elif not hits:
            self.status.setText("")
            self.empty.show()
        self.more_button.setVisible(shown < self._total)

        if self._offset == 0:
            self.scroll.verticalScrollBar().setValue(0)

    def _set_loading(self, loading: bool) -> None:
        self._loading = loading
        self.progress.setVisible(loading)
        self.more_button.setEnabled(not loading)
        if loading:
            self.status.setText("Searching Modrinth...")

    # ---- install ------------------------------------------------------
    def _target(self) -> tuple[ModFolder | None, str]:
        folder = self.ctx.selected
        game_version = self.version_combo.currentText().strip()
        if folder is None:
            self.ctx.notify("Create a version folder first, then install mods into it.", "error")
            self.ctx.navigate.emit("library")
        return folder, game_version

    def install_latest(self, hit: dict) -> None:
        folder, game_version = self._target()
        if folder is None:
            return
        self._set_loading(True)
        self.status.setText(f"Finding a build of {hit.get('title')}...")

        def done(versions):
            best = modrinth.pick_best_version(versions)
            if best is None:
                self._set_loading(False)
                self.status.setText("")
                self.ctx.notify(
                    f"{hit.get('title')} has no Fabric build for Minecraft {game_version}.",
                    "error")
                return
            self._do_install(folder, best, game_version)

        def failed(message):
            self._set_loading(False)
            self.ctx.notify(f"Could not load versions: {message}", "error")

        tasks.run_task(modrinth.project_versions, hit.get("project_id", ""),
                       game_version, "fabric", on_done=done, on_error=failed)

    def choose_version(self, hit: dict) -> None:
        folder, game_version = self._target()
        if folder is None:
            return
        self._set_loading(True)

        def done(versions):
            self._set_loading(False)
            if not versions:
                self.ctx.notify(
                    f"No Fabric builds of {hit.get('title')} for Minecraft {game_version}.",
                    "error")
                return
            dialog = VersionPickerDialog(hit.get("title", "mod"), versions, self)
            if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected:
                self._do_install(folder, dialog.selected, game_version)

        tasks.run_task(modrinth.project_versions, hit.get("project_id", ""),
                       game_version, "fabric",
                       on_done=done,
                       on_error=lambda m: (self._set_loading(False),
                                           self.ctx.notify(f"Failed: {m}", "error")))

    def _do_install(self, folder: ModFolder, version_data: dict, game_version: str) -> None:
        self._set_loading(True)
        self.status.setText(f"Installing {version_data.get('name', 'mod')}...")

        def done(report):
            self._set_loading(False)
            self.status.setText("")
            self.ctx.folderContentChanged.emit()
            self.ctx.foldersChanged.emit()
            bits = []
            if report.installed:
                bits.append(f"installed {len(report.installed)}")
            if report.replaced:
                bits.append(f"updated {len(report.replaced)}")
            if report.skipped:
                bits.append(f"{len(report.skipped)} already present")
            message = f"{folder.name}: " + (", ".join(bits) if bits else "nothing to do") + "."
            if report.warnings:
                message += "\n" + report.warnings[0]
            self.ctx.notify(message, "error" if (report.warnings and not report.total) else "success")
            self.run_search()

        def failed(message):
            self._set_loading(False)
            self.status.setText("")
            self.ctx.notify(f"Install failed: {message}", "error")

        tasks.run_task(
            installer.install_version, folder, version_data, game_version,
            with_dependencies=True, on_done=done, on_error=failed,
        )
