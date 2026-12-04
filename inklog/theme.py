"""Paper-white comic sketchbook theme constants and QSS stylesheet."""

from __future__ import annotations

from PySide6.QtGui import QFont, QFontDatabase

PAPER_BG = "#FFFFFF"
CREAM_PAPER = "#FFFDF7"
PAPER_ALT = "#F4F4F5"
INK = "#18181B"
INK_MUTED = "#52525B"
INK_SUBTLE = "#71717A"

ACCENT_YELLOW = "#FFE156"
ACCENT_MINT = "#72EFDD"
ACCENT_CORAL = "#FF758F"
ACCENT_GREEN = "#A8F5B3"
ACCENT_LAVENDER = "#D4BBFF"
ACCENT_TANGERINE = "#FFD166"

PREFERRED_COMIC_FONTS = [
    "Comic Neue",
    "Patrick Hand",
    "Balsamiq Sans",
    "FantasqueSansM Nerd Font",
    "DejaVu Sans",
    "Noto Sans",
]


def pick_comic_font_family() -> str:
    """Select the best available comic/sketchbook font on this system."""
    installed = set(QFontDatabase.families())
    for candidate in PREFERRED_COMIC_FONTS:
        if candidate in installed:
            return candidate
    return QFont().defaultFamily()


def build_app_font(point_size: int = 11) -> QFont:
    """Create the base application QFont."""
    font = QFont(pick_comic_font_family(), point_size)
    font.setStyleHint(QFont.StyleHint.SansSerif)
    return font


def build_stylesheet(font_family: str) -> str:
    """Return the global paper-white comic QSS stylesheet."""
    return f"""
    QWidget {{
        background-color: {PAPER_BG};
        color: {INK};
        font-family: "{font_family}", "DejaVu Sans", sans-serif;
        font-size: 14px;
    }}

    QLabel {{
        background-color: transparent;
    }}

    QMainWindow, QDialog {{
        background-color: {PAPER_BG};
    }}

    QScrollArea {{
        background-color: transparent;
        border: none;
    }}

    QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QTimeEdit, QDateEdit {{
        background-color: {PAPER_BG};
        color: {INK};
        border: 2px solid {INK};
        border-radius: 10px;
        padding: 6px 10px;
        selection-background-color: {ACCENT_YELLOW};
        selection-color: {INK};
    }}

    QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QDateEdit:focus {{
        border: 2.5px solid {INK};
        background-color: {CREAM_PAPER};
    }}

    QComboBox::drop-down, QDateEdit::drop-down {{
        border-left: 2px solid {INK};
        width: 24px;
        background-color: {ACCENT_YELLOW};
        border-top-right-radius: 8px;
        border-bottom-right-radius: 8px;
    }}

    QPushButton {{
        background-color: {PAPER_BG};
        color: {INK};
        border: 2px solid {INK};
        border-radius: 10px;
        padding: 6px 14px;
        font-weight: 700;
        min-height: 28px;
    }}

    QPushButton[compactIcon="true"] {{
        padding: 2px 6px;
        min-width: 30px;
        min-height: 28px;
    }}

    QPushButton:hover {{
        background-color: {ACCENT_YELLOW};
    }}

    QPushButton:pressed {{
        background-color: {ACCENT_TANGERINE};
        padding-top: 8px;
        padding-bottom: 4px;
    }}

    QPushButton[comicVariant="primary"] {{
        background-color: {ACCENT_YELLOW};
    }}

    QPushButton[comicVariant="primary"]:hover {{
        background-color: {ACCENT_TANGERINE};
    }}

    QPushButton[comicVariant="mint"] {{
        background-color: {ACCENT_MINT};
    }}

    QPushButton[comicVariant="mint"]:hover {{
        background-color: {ACCENT_GREEN};
    }}

    QPushButton[comicVariant="danger"] {{
        background-color: {PAPER_BG};
        color: {INK};
    }}

    QPushButton[comicVariant="danger"]:hover {{
        background-color: {ACCENT_CORAL};
    }}

    QPushButton[comicTab="true"] {{
        background-color: {PAPER_BG};
        border: 2px solid {INK};
        border-radius: 11px;
        padding: 7px 16px;
        font-weight: 700;
    }}

    QPushButton[comicTab="true"]:checked {{
        background-color: {ACCENT_YELLOW};
    }}

    QTableWidget {{
        background-color: {PAPER_BG};
        gridline-color: {INK};
        border: 2px solid {INK};
        border-radius: 10px;
        selection-background-color: {CREAM_PAPER};
        selection-color: {INK};
    }}

    QHeaderView::section {{
        background-color: {CREAM_PAPER};
        color: {INK};
        border: 1px solid {INK};
        padding: 6px 8px;
        font-weight: 700;
    }}

    QScrollBar:vertical {{
        background: {PAPER_BG};
        width: 12px;
        border-left: 2px solid {INK};
    }}

    QScrollBar::handle:vertical {{
        background: {ACCENT_YELLOW};
        border: 2px solid {INK};
        border-radius: 5px;
        min-height: 28px;
    }}

    QScrollBar:horizontal {{
        background: {PAPER_BG};
        height: 12px;
        border-top: 2px solid {INK};
    }}

    QScrollBar::handle:horizontal {{
        background: {ACCENT_MINT};
        border: 2px solid {INK};
        border-radius: 5px;
        min-width: 28px;
    }}

    QToolTip {{
        background-color: {ACCENT_YELLOW};
        color: {INK};
        border: 2px solid {INK};
        padding: 4px 8px;
        font-weight: 600;
    }}
    """
