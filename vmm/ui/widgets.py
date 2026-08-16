"""Reusable UI building blocks."""

from __future__ import annotations

import hashlib
import os

from PyQt6.QtCore import (QEasingCurve, QPoint, QPropertyAnimation, QRect, QSize, Qt,
                          QTimer, pyqtSignal)
from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import (QCheckBox, QDialog, QFrame, QGraphicsOpacityEffect, QHBoxLayout,
                             QLabel, QLineEdit, QPushButton, QScrollArea, QSizePolicy,
                             QVBoxLayout, QWidget)

from . import icons, theme

C = theme.C


# ---------------------------------------------------------------------------
# Small factories
# ---------------------------------------------------------------------------

def label(text: str, name: str = "", wrap: bool = False) -> QLabel:
    lbl = QLabel(text)
    if name:
        lbl.setObjectName(name)
    lbl.setWordWrap(wrap)
    return lbl


def badge(text: str, tone: str = "default") -> QLabel:
    lbl = QLabel(text)
    lbl.setProperty("badge", tone)
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lbl.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    return lbl


def button(text: str, variant: str = "", icon_name: str = "", tooltip: str = "") -> QPushButton:
    btn = QPushButton(text)
    if variant:
        btn.setProperty("variant", variant)
    if icon_name:
        color = "#0b1020" if variant == "primary" else C["text_dim"]
        btn.setIcon(icons.icon(icon_name, color, 16, 2.0))
        btn.setIconSize(QSize(16, 16))
    if tooltip:
        btn.setToolTip(tooltip)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    return btn


def icon_button(icon_name: str, tooltip: str = "", color: str = "", size: int = 16) -> QPushButton:
    btn = QPushButton()
    btn.setProperty("variant", "icon")
    btn.setIcon(icons.icon(icon_name, color or C["text_muted"], size))
    btn.setIconSize(QSize(size, size))
    btn.setFixedSize(size + 14, size + 14)
    btn.setToolTip(tooltip)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    return btn


def divider(vertical: bool = False) -> QFrame:
    line = QFrame()
    line.setObjectName("VDivider" if vertical else "Divider")
    if vertical:
        line.setFixedWidth(1)
    else:
        line.setFixedHeight(1)
    return line


def card(flat: bool = False) -> QFrame:
    frame = QFrame()
    frame.setObjectName("CardFlat" if flat else "Card")
    return frame


def scroll_area(content: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setWidget(content)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setFrameShape(QFrame.Shape.NoFrame)
    return area


def check_box(text: str, checked: bool = False) -> QCheckBox:
    box = QCheckBox(text)
    box.setChecked(checked)
    box.setCursor(Qt.CursorShape.PointingHandCursor)
    return box


# ---------------------------------------------------------------------------
# Pixmap helpers
# ---------------------------------------------------------------------------

def rounded_pixmap(data: bytes | None, size: int = 40, radius: int = 9) -> QPixmap | None:
    if not data:
        return None
    source = QPixmap()
    if not source.loadFromData(data):
        return None
    scaled = source.scaled(
        size, size,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    result = QPixmap(size, size)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(0, 0, size, size, radius, radius)
    painter.setClipPath(path)
    offset_x = (size - scaled.width()) // 2
    offset_y = (size - scaled.height()) // 2
    painter.drawPixmap(offset_x, offset_y, scaled)
    painter.end()
    return result


_PLACEHOLDER_COLORS = [
    "#3b5bdb", "#0b7285", "#2b8a3e", "#e8590c", "#862e9c",
    "#c92a2a", "#5c7cfa", "#087f5b", "#a61e4d", "#5f3dc4",
]


def letter_pixmap(text: str, size: int = 40, radius: int = 9) -> QPixmap:
    """Deterministic coloured tile with an initial - used when no icon exists."""
    text = (text or "?").strip() or "?"
    digest = hashlib.md5(text.lower().encode("utf-8")).digest()
    base = QColor(_PLACEHOLDER_COLORS[digest[0] % len(_PLACEHOLDER_COLORS)])

    result = QPixmap(size, size)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(0, 0, size, size, radius, radius)
    painter.fillPath(path, QBrush(base.darker(140)))
    painter.setPen(QColor(255, 255, 255, 225))
    font = QFont()          # the app's resolved UI font, whatever this platform picked
    font.setPixelSize(int(size * 0.46))
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(QRect(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, text[0].upper())
    painter.end()
    return result


def elide_path(path, keep: int = 3) -> str:
    """Shorten a long path to its last few components, using the native separator."""
    text = str(path)
    parts = [p for p in text.replace("\\", "/").split("/") if p]
    if len(parts) <= keep:
        return text
    return "…" + os.sep + os.sep.join(parts[-keep:])


def icon_label(size: int = 40) -> QLabel:
    lbl = QLabel()
    lbl.setFixedSize(size, size)
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return lbl


# ---------------------------------------------------------------------------
# Search input
# ---------------------------------------------------------------------------

class SearchInput(QLineEdit):
    """Line edit with a leading magnifier and a debounced `searchChanged`."""

    searchChanged = pyqtSignal(str)

    def __init__(self, placeholder: str = "Search...", delay: int = 280, parent=None):
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        action = self.addAction(
            icons.icon("search", C["text_muted"], 15),
            QLineEdit.ActionPosition.LeadingPosition,
        )
        action.setEnabled(False)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(delay)
        self._timer.timeout.connect(lambda: self.searchChanged.emit(self.text().strip()))
        self.textChanged.connect(lambda _: self._timer.start())

    def flush(self) -> None:
        self._timer.stop()
        self.searchChanged.emit(self.text().strip())


# ---------------------------------------------------------------------------
# Empty state
# ---------------------------------------------------------------------------

class EmptyState(QWidget):
    def __init__(self, icon_name: str, title: str, message: str = "", parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 48, 24, 48)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        glyph = QLabel()
        glyph.setPixmap(icons.pixmap(icon_name, C["border_strong"], 44, 1.5))
        glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(glyph)

        head = label(title)
        head.setStyleSheet(f"font-size: 14px; font-weight: 600; color: {C['text_dim']};")
        head.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(head)

        if message:
            body = label(message, "Muted", wrap=True)
            body.setAlignment(Qt.AlignmentFlag.AlignCenter)
            body.setMaximumWidth(420)
            layout.addWidget(body, alignment=Qt.AlignmentFlag.AlignCenter)

        self._layout = layout

    def add_action(self, widget: QWidget) -> None:
        self._layout.addSpacing(6)
        self._layout.addWidget(widget, alignment=Qt.AlignmentFlag.AlignCenter)


# ---------------------------------------------------------------------------
# Toasts
# ---------------------------------------------------------------------------

class Toast(QFrame):
    def __init__(self, message: str, tone: str = "info", parent=None):
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setProperty("tone", tone)

        row = QHBoxLayout(self)
        row.setContentsMargins(14, 11, 16, 11)
        row.setSpacing(10)

        glyph_name = {"success": "check", "error": "alert"}.get(tone, "info")
        glyph_color = {"success": C["success"], "error": C["danger"]}.get(tone, C["accent"])
        glyph = QLabel()
        glyph.setPixmap(icons.pixmap(glyph_name, glyph_color, 17))
        glyph.setFixedWidth(17)
        row.addWidget(glyph, alignment=Qt.AlignmentFlag.AlignTop)

        text = QLabel(message)
        text.setWordWrap(True)
        text.setMaximumWidth(320)
        row.addWidget(text, 1)

        self.setMaximumWidth(400)
        self.adjustSize()


class ToastHost(QWidget):
    """Stacks transient messages in the bottom-right of its parent."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._toasts: list[Toast] = []
        parent.installEventFilter(self)

    def show_message(self, message: str, tone: str = "info", duration: int = 4200) -> None:
        toast = Toast(message, tone, self.parentWidget())
        toast.show()
        self._toasts.append(toast)
        self._reflow()

        effect = QGraphicsOpacityEffect(toast)
        toast.setGraphicsEffect(effect)
        fade_in = QPropertyAnimation(effect, b"opacity", toast)
        fade_in.setDuration(160)
        fade_in.setStartValue(0.0)
        fade_in.setEndValue(1.0)
        fade_in.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

        def dismiss() -> None:
            fade_out = QPropertyAnimation(effect, b"opacity", toast)
            fade_out.setDuration(220)
            fade_out.setStartValue(1.0)
            fade_out.setEndValue(0.0)
            fade_out.setEasingCurve(QEasingCurve.Type.InCubic)
            fade_out.finished.connect(lambda: self._remove(toast))
            fade_out.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

        QTimer.singleShot(duration, dismiss)

    def _remove(self, toast: Toast) -> None:
        if toast in self._toasts:
            self._toasts.remove(toast)
        toast.deleteLater()
        self._reflow()

    def _reflow(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        margin = 18
        y = parent.height() - margin
        for toast in reversed(self._toasts):
            toast.adjustSize()
            y -= toast.height()
            toast.move(QPoint(parent.width() - toast.width() - margin, y))
            toast.raise_()
            y -= 8

    def eventFilter(self, obj, event):  # noqa: N802 - Qt naming
        if obj is self.parentWidget() and event.type() == event.Type.Resize:
            self._reflow()
        return False


# ---------------------------------------------------------------------------
# Confirmation dialog
# ---------------------------------------------------------------------------

class ConfirmDialog(QDialog):
    """A styled yes/no dialog that can list the exact changes about to happen."""

    def __init__(
        self,
        title: str,
        message: str,
        details: list[str] | None = None,
        confirm_text: str = "Confirm",
        tone: str = "primary",
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(440)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 20, 22, 18)
        outer.setSpacing(14)

        head = label(title)
        head.setStyleSheet("font-size: 16px; font-weight: 700;")
        outer.addWidget(head)

        body = label(message, "Dim", wrap=True)
        outer.addWidget(body)

        if details:
            box = card(flat=True)
            box_layout = QVBoxLayout(box)
            box_layout.setContentsMargins(12, 10, 12, 10)
            box_layout.setSpacing(3)
            for line in details[:14]:
                item = label(line, "Mono")
                item.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                box_layout.addWidget(item)
            if len(details) > 14:
                box_layout.addWidget(label(f"...and {len(details) - 14} more", "Muted"))
            outer.addWidget(box)

        self.remember = None
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        cancel = button("Cancel")
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        confirm = button(confirm_text, tone)
        confirm.clicked.connect(self.accept)
        confirm.setDefault(True)
        row.addWidget(confirm)
        outer.addLayout(row)

    def add_remember_option(self, text: str) -> None:
        self.remember = check_box(text)
        self.layout().insertWidget(self.layout().count() - 1, self.remember)

    @property
    def remembered(self) -> bool:
        return bool(self.remember and self.remember.isChecked())
