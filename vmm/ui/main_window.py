"""Application shell - sidebar navigation around the stacked pages."""

from __future__ import annotations

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QIcon, QKeySequence, QShortcut
from PyQt6.QtWidgets import (QButtonGroup, QHBoxLayout, QLabel, QMainWindow, QPushButton,
                             QStackedWidget, QVBoxLayout, QWidget)

from .. import APP_NAME, APP_VERSION, paths
from ..config import Settings
from . import icons, theme, widgets as w
from .context import AppContext
from .page_browse import BrowsePage
from .page_install import InstallPage
from .page_library import LibraryPage
from .page_settings import SettingsPage

C = theme.C

NAV = [
    ("library", "Library", "layers"),
    ("browse", "Browse mods", "search"),
    ("install", "Install Fabric", "download-cloud"),
    ("settings", "Settings", "settings"),
]


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings):
        super().__init__()
        self.ctx = AppContext(settings)

        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(1040, 660)
        self.setWindowIcon(self._app_icon())

        root = QWidget()
        root.setObjectName("Root")
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.stack = QStackedWidget()
        self.pages: dict[str, QWidget] = {
            "library": LibraryPage(self.ctx),
            "browse": BrowsePage(self.ctx),
            "install": InstallPage(self.ctx),
            "settings": SettingsPage(self.ctx),
        }
        self._order = [key for key, _, _ in NAV]
        for key in self._order:
            self.stack.addWidget(self.pages[key])

        layout.addWidget(self._build_sidebar())
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        self.toasts = w.ToastHost(self)
        self.ctx.toast.connect(self.toasts.show_message)
        self.ctx.navigate.connect(self.go_to)
        self.ctx.settingsChanged.connect(self._refresh_footer)
        self.ctx.foldersChanged.connect(self._refresh_footer)

        for index, (key, _, _) in enumerate(NAV, start=1):
            shortcut = QShortcut(QKeySequence(f"Ctrl+{index}"), self)
            shortcut.activated.connect(lambda k=key: self.go_to(k))

        self._restore_geometry()
        self.pages["library"].reload_folders()
        self.go_to("library")
        self._refresh_footer()

    @staticmethod
    def _app_icon() -> QIcon:
        """Prefer the packaged multi-size icon; fall back to the drawn glyph."""
        packaged = paths.resource_path("assets", "icon.ico")
        if not packaged.is_file():
            packaged = paths.resource_path("assets", "icon.png")
        if packaged.is_file():
            icon = QIcon(str(packaged))
            if not icon.isNull():
                return icon
        return icons.icon("layers", C["accent"], 64)

    # ---- sidebar ------------------------------------------------------
    def _build_sidebar(self) -> QWidget:
        panel = QWidget()
        panel.setObjectName("Sidebar")
        panel.setFixedWidth(212)

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 18, 12, 14)
        layout.setSpacing(4)

        brand = QHBoxLayout()
        brand.setSpacing(9)
        mark = QLabel()
        mark.setPixmap(icons.pixmap("layers", C["accent"], 26))
        mark.setFixedWidth(26)
        brand.addWidget(mark, alignment=Qt.AlignmentFlag.AlignVCenter)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        titles.addWidget(w.label("Mod Manager", "BrandTitle"))
        titles.addWidget(w.label(f"for Fabric · v{APP_VERSION}", "BrandSub"))
        brand.addLayout(titles)
        brand.addStretch(1)
        layout.addLayout(brand)
        layout.addSpacing(18)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons: dict[str, QPushButton] = {}
        for key, text, icon_name in NAV:
            button = QPushButton(f"  {text}")
            button.setObjectName("NavButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setIcon(icons.icon(icon_name, C["text_dim"], 17))
            button.setIconSize(QSize(17, 17))
            button.clicked.connect(lambda _checked, k=key: self.go_to(k))
            self.nav_group.addButton(button)
            self.nav_buttons[key] = button
            layout.addWidget(button)

        layout.addStretch(1)
        layout.addWidget(w.divider())
        layout.addSpacing(8)

        self.footer_title = w.label("MINECRAFT", "SectionTitle")
        layout.addWidget(self.footer_title)
        self.footer = w.label("", "Muted", wrap=True)
        self.footer.setStyleSheet("font-size: 11px;")
        layout.addWidget(self.footer)
        return panel

    def _refresh_footer(self) -> None:
        path = self.ctx.settings.minecraft_path
        if paths.looks_like_minecraft_dir(path):
            mods = self.ctx.settings.mods_path
            count = 0
            if mods.is_dir():
                count = sum(1 for p in mods.iterdir()
                            if p.is_file() and p.suffix.lower() == ".jar")
            self.footer.setText(f"{count} mod{'' if count == 1 else 's'} active\n{path.name}")
            self.footer.setStyleSheet(f"font-size: 11px; color: {C['text_muted']};")
        else:
            self.footer.setText("Folder not found - open Settings")
            self.footer.setStyleSheet(f"font-size: 11px; color: {C['danger']};")

    # ---- navigation ---------------------------------------------------
    def go_to(self, key: str) -> None:
        if key not in self.pages:
            return
        page = self.pages[key]
        self.stack.setCurrentWidget(page)
        button = self.nav_buttons.get(key)
        if button is not None:
            button.setChecked(True)
        for name, icon_name in ((k, i) for k, _, i in NAV):
            colour = C["text"] if name == key else C["text_dim"]
            self.nav_buttons[name].setIcon(icons.icon(icon_name, colour, 17))
        if hasattr(page, "on_shown"):
            page.on_shown()
        self._refresh_footer()

    # ---- geometry -----------------------------------------------------
    def _restore_geometry(self) -> None:
        saved = self.ctx.settings.window_geometry
        if len(saved) == 4 and all(isinstance(v, int) for v in saved):
            x, y, width, height = saved
            if width >= 900 and height >= 600:
                self.setGeometry(x, y, width, height)
                return
        self.resize(1180, 760)

    def closeEvent(self, event):  # noqa: N802 - Qt naming
        geometry = self.geometry()
        self.ctx.settings.window_geometry = [
            geometry.x(), geometry.y(), geometry.width(), geometry.height()]
        try:
            self.ctx.settings.save()
        except OSError:
            pass
        super().closeEvent(event)
