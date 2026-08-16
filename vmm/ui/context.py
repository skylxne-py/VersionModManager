"""Shared application state passed to every page."""

from __future__ import annotations

from PyQt6.QtCore import QObject, pyqtSignal

from ..config import Settings
from ..library import Library, ModFolder


class AppContext(QObject):
    """Holds settings plus the library, and broadcasts changes between pages."""

    foldersChanged = pyqtSignal()          # a folder was created/renamed/deleted
    folderContentChanged = pyqtSignal()    # mods inside the current folder changed
    selectionChanged = pyqtSignal(str)     # active folder name (may be "")
    settingsChanged = pyqtSignal()
    toast = pyqtSignal(str, str)           # message, tone
    navigate = pyqtSignal(str)             # page key

    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self.library = Library(settings.library_path)
        self._selected = settings.selected_folder

    # ---- library ------------------------------------------------------
    def rebuild_library(self) -> None:
        self.library = Library(self.settings.library_path)
        self.foldersChanged.emit()

    @property
    def selected_name(self) -> str:
        return self._selected

    @property
    def selected(self) -> ModFolder | None:
        if not self._selected:
            return None
        return self.library.get(self._selected)

    def select(self, name: str) -> None:
        if name == self._selected:
            return
        self._selected = name
        self.settings.selected_folder = name
        self.settings.save()
        self.selectionChanged.emit(name)

    def ensure_selection(self) -> None:
        """Fall back to the first folder if the remembered one is gone."""
        folders = self.library.folders()
        names = [f.name for f in folders]
        if self._selected in names:
            return
        self.select(names[0] if names else "")

    def save_settings(self) -> None:
        self.settings.save()
        self.settingsChanged.emit()

    def notify(self, message: str, tone: str = "info") -> None:
        self.toast.emit(message, tone)
