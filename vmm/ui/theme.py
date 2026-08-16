"""Colour palette and application stylesheet."""

from __future__ import annotations

C = {
    "bg": "#0e1015",
    "sidebar": "#12151c",
    "surface": "#171b23",
    "surface_hover": "#1d222c",
    "elevated": "#1f2430",
    "border": "#252b37",
    "border_strong": "#343d4d",
    "text": "#e8ebf2",
    "text_dim": "#98a2b6",
    "text_muted": "#69738a",
    "accent": "#5b8cff",
    "accent_hover": "#6f9bff",
    "accent_pressed": "#4a7aeb",
    "accent_soft": "#1b2740",
    "success": "#34d399",
    "success_soft": "#12291f",
    "warning": "#fbbf24",
    "danger": "#f87171",
    "danger_soft": "#331d22",
}

# Windows, then macOS, then the common Linux desktop fonts.
FONT_STACK = (
    '"Segoe UI Variable Display", "Segoe UI", '
    '-apple-system, "SF Pro Text", "Helvetica Neue", '
    'Inter, "Noto Sans", Cantarell, Ubuntu, "DejaVu Sans", '
    'system-ui, sans-serif'
)
MONO_STACK = (
    '"Cascadia Mono", Consolas, '
    '"SF Mono", Menlo, '
    '"JetBrains Mono", "Liberation Mono", "DejaVu Sans Mono", monospace'
)


def stylesheet(assets: dict | None = None) -> str:
    """Build the app stylesheet. ``assets`` maps indicator names to svg paths."""
    assets = assets or {}

    def image(name: str) -> str:
        path = assets.get(name)
        return f"image: url({path});" if path else ""

    check_rule = image("check")
    dash_rule = image("dash")
    chevron_down = image("chevron_down")
    chevron_up = image("chevron_up")
    radio_off = image("radio_off")
    radio_on = image("radio_on")
    return f"""
* {{
    font-family: {FONT_STACK};
    font-size: 13px;
    color: {C['text']};
    outline: none;
}}

QWidget#Root, QMainWindow, QDialog {{
    background: {C['bg']};
}}

/* ---------------- Sidebar ---------------- */
QWidget#Sidebar {{
    background: {C['sidebar']};
    border-right: 1px solid {C['border']};
}}
QLabel#BrandTitle {{
    font-size: 15px;
    font-weight: 700;
    color: {C['text']};
    letter-spacing: 0.2px;
}}
QLabel#BrandSub {{
    font-size: 11px;
    color: {C['text_muted']};
}}
QLabel#NavSection {{
    font-size: 10px;
    font-weight: 700;
    color: {C['text_muted']};
    letter-spacing: 1.1px;
    padding: 0 10px;
}}
QPushButton#NavButton {{
    background: transparent;
    border: none;
    border-radius: 8px;
    padding: 9px 12px;
    text-align: left;
    font-size: 13px;
    font-weight: 500;
    color: {C['text_dim']};
}}
QPushButton#NavButton:hover {{
    background: {C['surface_hover']};
    color: {C['text']};
}}
QPushButton#NavButton:checked {{
    background: {C['accent_soft']};
    color: {C['text']};
    font-weight: 600;
}}

/* ---------------- Typography ---------------- */
QLabel#PageTitle {{
    font-size: 21px;
    font-weight: 700;
}}
QLabel#PageSubtitle {{
    font-size: 12px;
    color: {C['text_muted']};
}}
QLabel#SectionTitle {{
    font-size: 11px;
    font-weight: 700;
    color: {C['text_muted']};
    letter-spacing: 0.9px;
}}
QLabel#Dim {{ color: {C['text_dim']}; }}
QLabel#Muted {{ color: {C['text_muted']}; font-size: 12px; }}
QLabel#ModTitle {{ font-size: 13px; font-weight: 600; }}
QLabel#Mono {{ font-family: {MONO_STACK}; font-size: 11px; color: {C['text_muted']}; }}

/* ---------------- Buttons ---------------- */
QPushButton {{
    background: {C['elevated']};
    border: 1px solid {C['border_strong']};
    border-radius: 7px;
    padding: 7px 14px;
    font-size: 12px;
    font-weight: 600;
    color: {C['text']};
}}
QPushButton:hover  {{ background: {C['surface_hover']}; border-color: {C['text_muted']}; }}
QPushButton:pressed {{ background: {C['surface']}; }}
QPushButton:disabled {{
    background: {C['surface']};
    color: {C['text_muted']};
    border-color: {C['border']};
}}

QPushButton[variant="primary"] {{
    background: {C['accent']};
    border: 1px solid {C['accent']};
    color: #0b1020;
}}
QPushButton[variant="primary"]:hover  {{ background: {C['accent_hover']}; border-color: {C['accent_hover']}; }}
QPushButton[variant="primary"]:pressed {{ background: {C['accent_pressed']}; }}
QPushButton[variant="primary"]:disabled {{
    background: {C['accent_soft']};
    border-color: {C['accent_soft']};
    color: {C['text_muted']};
}}

QPushButton[variant="danger"] {{
    background: transparent;
    border: 1px solid {C['border_strong']};
    color: {C['danger']};
}}
QPushButton[variant="danger"]:hover {{ background: {C['danger_soft']}; border-color: {C['danger']}; }}

QPushButton[variant="ghost"] {{
    background: transparent;
    border: 1px solid transparent;
    color: {C['text_dim']};
    padding: 6px 9px;
}}
QPushButton[variant="ghost"]:hover {{ background: {C['surface_hover']}; color: {C['text']}; }}

QPushButton[variant="icon"] {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 5px;
}}
QPushButton[variant="icon"]:hover {{ background: {C['surface_hover']}; }}

/* ---------------- Inputs ---------------- */
QLineEdit, QPlainTextEdit, QTextEdit {{
    background: {C['surface']};
    border: 1px solid {C['border_strong']};
    border-radius: 7px;
    padding: 7px 11px;
    selection-background-color: {C['accent']};
    selection-color: #0b1020;
}}
QLineEdit:focus, QPlainTextEdit:focus {{ border-color: {C['accent']}; }}
QLineEdit::placeholder {{ color: {C['text_muted']}; }}

QComboBox {{
    background: {C['surface']};
    border: 1px solid {C['border_strong']};
    border-radius: 7px;
    padding: 6px 11px;
    min-height: 18px;
}}
QComboBox:hover {{ border-color: {C['text_muted']}; }}
QComboBox:focus {{ border-color: {C['accent']}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{
    {chevron_down}
    width: 12px;
    height: 12px;
    margin-right: 8px;
}}
QComboBox QAbstractItemView {{
    background: {C['elevated']};
    border: 1px solid {C['border_strong']};
    border-radius: 7px;
    padding: 4px;
    selection-background-color: {C['accent_soft']};
    outline: none;
}}

QSpinBox {{
    background: {C['surface']};
    border: 1px solid {C['border_strong']};
    border-radius: 7px;
    padding: 6px 8px;
}}
QSpinBox:focus {{ border-color: {C['accent']}; }}
QSpinBox::up-button, QSpinBox::down-button {{
    background: transparent;
    border: none;
    width: 18px;
}}
QSpinBox::up-arrow {{ {chevron_up} width: 10px; height: 10px; }}
QSpinBox::down-arrow {{ {chevron_down} width: 10px; height: 10px; }}

/* ---------------- Checkboxes & radios ---------------- */
QCheckBox, QRadioButton {{ spacing: 8px; color: {C['text_dim']}; }}
QCheckBox::indicator {{
    width: 16px; height: 16px;
    border: 1px solid {C['border_strong']};
    border-radius: 5px;
    background: {C['surface']};
}}
QCheckBox::indicator:hover {{ border-color: {C['accent']}; }}
QCheckBox::indicator:checked {{
    background: {C['accent']};
    border-color: {C['accent']};
    {check_rule}
}}
QCheckBox::indicator:indeterminate {{
    background: {C['accent']};
    border-color: {C['accent']};
    {dash_rule}
}}
/* Round indicators are drawn as svg - QSS border-radius breaks with thick borders. */
QRadioButton::indicator {{
    width: 17px; height: 17px;
    border: none;
    background: transparent;
    {radio_off}
}}
QRadioButton::indicator:checked {{ {radio_on} }}

/* ---------------- Lists ---------------- */
QListWidget {{
    background: transparent;
    border: none;
    outline: none;
}}
QListWidget::item {{
    border-radius: 8px;
    margin: 2px 0;
    padding: 0;
}}
QListWidget::item:selected {{ background: transparent; }}

QListWidget#FolderList::item {{ padding: 0; }}

/* ---------------- Cards & frames ---------------- */
QFrame#Card {{
    background: {C['surface']};
    border: 1px solid {C['border']};
    border-radius: 10px;
}}
QFrame#Card:hover {{ border-color: {C['border_strong']}; }}
QFrame#CardFlat {{
    background: {C['surface']};
    border: 1px solid {C['border']};
    border-radius: 10px;
}}
QFrame#Panel {{
    background: {C['sidebar']};
    border: 1px solid {C['border']};
    border-radius: 10px;
}}
QFrame#Divider {{ background: {C['border']}; max-height: 1px; border: none; }}
QFrame#VDivider {{ background: {C['border']}; max-width: 1px; border: none; }}

/* ---------------- Badges ---------------- */
QLabel[badge="default"] {{
    background: {C['elevated']};
    color: {C['text_dim']};
    border: 1px solid {C['border_strong']};
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 10px;
    font-weight: 700;
}}
QLabel[badge="accent"] {{
    background: {C['accent_soft']};
    color: {C['accent_hover']};
    border: 1px solid {C['accent_soft']};
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 10px;
    font-weight: 700;
}}
QLabel[badge="success"] {{
    background: {C['success_soft']};
    color: {C['success']};
    border: 1px solid {C['success_soft']};
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 10px;
    font-weight: 700;
}}
QLabel[badge="danger"] {{
    background: {C['danger_soft']};
    color: {C['danger']};
    border: 1px solid {C['danger_soft']};
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 10px;
    font-weight: 700;
}}

/* ---------------- Scrollbars ---------------- */
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}

QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {C['border_strong']};
    border-radius: 4px;
    min-height: 32px;
}}
QScrollBar::handle:vertical:hover {{ background: {C['text_muted']}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}

QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {C['border_strong']};
    border-radius: 4px;
    min-width: 32px;
}}
QScrollBar::handle:horizontal:hover {{ background: {C['text_muted']}; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: none; }}

/* ---------------- Progress ---------------- */
QProgressBar {{
    background: {C['elevated']};
    border: none;
    border-radius: 4px;
    height: 6px;
    text-align: center;
    color: transparent;
}}
QProgressBar::chunk {{
    background: {C['accent']};
    border-radius: 4px;
}}

/* ---------------- Tooltips & menus ---------------- */
QToolTip {{
    background: {C['elevated']};
    color: {C['text']};
    border: 1px solid {C['border_strong']};
    border-radius: 6px;
    padding: 5px 8px;
}}
QMenu {{
    background: {C['elevated']};
    border: 1px solid {C['border_strong']};
    border-radius: 8px;
    padding: 5px;
}}
QMenu::item {{
    padding: 7px 24px 7px 12px;
    border-radius: 6px;
    color: {C['text_dim']};
}}
QMenu::item:selected {{ background: {C['accent_soft']}; color: {C['text']}; }}
QMenu::separator {{ height: 1px; background: {C['border']}; margin: 5px 8px; }}

/* ---------------- Toast ---------------- */
QFrame#Toast {{
    background: {C['elevated']};
    border: 1px solid {C['border_strong']};
    border-radius: 10px;
}}
QFrame#Toast[tone="success"] {{ border-color: {C['success']}; }}
QFrame#Toast[tone="error"] {{ border-color: {C['danger']}; }}
"""
