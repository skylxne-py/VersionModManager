from __future__ import annotations

from PyQt6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout, QLineEdit, QSpinBox,
                             QVBoxLayout)

from .. import fabric, tasks
from ..instances import IMPORTS, LOADER_AUTO, LOADER_VANILLA, Instance, split_args
from . import theme, widgets as w

C = theme.C

_MEMORY_GB = (2, 3, 4, 6, 8, 12, 16)


def _dialog_layout(dialog: QDialog, title: str, message: str) -> QVBoxLayout:
    dialog.setWindowTitle(title)
    dialog.setModal(True)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(22, 20, 22, 18)
    layout.setSpacing(10)
    head = w.label(title)
    head.setStyleSheet("font-size: 16px; font-weight: 700;")
    layout.addWidget(head)
    layout.addWidget(w.label(message, "Muted", wrap=True))
    return layout


class InstanceDialog(QDialog):
    def __init__(self, instance: Instance, parent=None):
        super().__init__(parent)
        self.instance = instance
        config = instance.config
        self.setMinimumWidth(520)
        layout = _dialog_layout(
            self, f"{instance.name} - instance settings",
            "These apply when you press Play on this folder. It has its own worlds, options "
            "and configs, separate from .minecraft.")

        layout.addWidget(w.label("FABRIC LOADER", "SectionTitle"))
        self.loader = QComboBox()
        self.loader.addItem("Automatic", LOADER_AUTO)
        self.loader.addItem("No loader (vanilla, mods are ignored)", LOADER_VANILLA)
        self._select(self.loader, config.loader, config.loader)
        layout.addWidget(self.loader)
        if instance.folder.game_version:
            tasks.run_task(fabric.loader_versions_for, instance.folder.game_version, False,
                           on_done=self._fill_loaders, on_error=lambda _: None)

        layout.addWidget(w.label("MEMORY", "SectionTitle"))
        self.memory = QComboBox()
        self.memory.addItem("Automatic (the game's recommended settings)", 0)
        for size in _MEMORY_GB:
            self.memory.addItem(f"{size} GB", size * 1024)
        self._select(self.memory, config.memory_mb, f"{config.memory_mb} MB")
        layout.addWidget(self.memory)

        layout.addWidget(w.label("EXTRA JVM ARGUMENTS", "SectionTitle"))
        self.jvm_args = QLineEdit(config.jvm_args)
        self.jvm_args.setPlaceholderText("Leave empty to use Mojang's recommended flags")
        layout.addWidget(self.jvm_args)

        layout.addWidget(w.label("JAVA", "SectionTitle"))
        java_row = QHBoxLayout()
        self.java_path = QLineEdit(config.java_path)
        self.java_path.setPlaceholderText("Automatic - the version Minecraft asks for")
        java_row.addWidget(self.java_path, 1)
        browse = w.button("Browse", "", "folder")
        browse.clicked.connect(self._browse_java)
        java_row.addWidget(browse)
        layout.addLayout(java_row)

        layout.addWidget(w.label("WINDOW SIZE", "SectionTitle"))
        size_row = QHBoxLayout()
        self.custom_size = w.check_box("Custom", bool(config.width and config.height))
        size_row.addWidget(self.custom_size)
        self.width_box, self.height_box = QSpinBox(), QSpinBox()
        for box, value, default in ((self.width_box, config.width, 1280),
                                    (self.height_box, config.height, 720)):
            box.setRange(320, 7680)
            box.setValue(value or default)
            box.setEnabled(self.custom_size.isChecked())
            self.custom_size.toggled.connect(box.setEnabled)
        size_row.addWidget(self.width_box)
        size_row.addWidget(w.label("x", "Muted"))
        size_row.addWidget(self.height_box)
        size_row.addStretch(1)
        layout.addLayout(size_row)

        self.error = w.label("", wrap=True)
        self.error.setStyleSheet(f"color: {C['danger']}; font-size: 12px;")
        self.error.hide()
        layout.addWidget(self.error)

        row = QHBoxLayout()
        row.addStretch(1)
        cancel = w.button("Cancel")
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        save = w.button("Save", "primary")
        save.setDefault(True)
        save.clicked.connect(self.accept)
        row.addWidget(save)
        layout.addLayout(row)

    @staticmethod
    def _select(combo: QComboBox, value, label: str) -> None:
        index = combo.findData(value)
        if index < 0:
            combo.addItem(label, value)
            index = combo.count() - 1
        combo.setCurrentIndex(index)

    def _fill_loaders(self, loaders: list) -> None:
        for entry in loaders:
            if self.loader.findData(entry["version"]) < 0:
                suffix = "" if entry.get("stable") else "  (unstable)"
                self.loader.addItem(entry["version"] + suffix, entry["version"])

    def _browse_java(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self, "Choose Java (javaw.exe or java)", self.java_path.text().strip())
        if chosen:
            self.java_path.setText(chosen)

    def accept(self) -> None:
        try:
            split_args(self.jvm_args.text())
        except ValueError as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        config = self.instance.config
        config.loader = self.loader.currentData()
        config.memory_mb = self.memory.currentData()
        config.jvm_args = self.jvm_args.text().strip()
        config.java_path = self.java_path.text().strip()
        custom = self.custom_size.isChecked()
        config.width = self.width_box.value() if custom else 0
        config.height = self.height_box.value() if custom else 0
        super().accept()


class ImportDialog(QDialog):
    def __init__(self, instance: Instance, first_launch: bool, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(460)
        title = f"First launch of {instance.name}" if first_launch else "Copy from .minecraft"
        layout = _dialog_layout(
            self, title,
            "This instance has its own game folder. Choose what to copy into it from "
            ".minecraft. Your originals stay where they are, and nothing already in the "
            "instance is replaced.")

        self._boxes = {}
        for key, (text, _) in IMPORTS.items():
            box = w.check_box(text, first_launch and key in ("options", "config"))
            layout.addWidget(box)
            self._boxes[key] = box

        row = QHBoxLayout()
        row.addStretch(1)
        cancel = w.button("Cancel")
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        confirm = w.button("Play" if first_launch else "Copy", "primary",
                           "play" if first_launch else "copy")
        confirm.setDefault(True)
        confirm.clicked.connect(self.accept)
        row.addWidget(confirm)
        layout.addLayout(row)

    @property
    def chosen(self) -> list[str]:
        return [key for key, box in self._boxes.items() if box.isChecked()]
