"""Custom comic-book style Qt widgets for InkLog."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QAbstractButton, QFrame, QLabel, QSizePolicy, QWidget

from inklog.theme import ACCENT_YELLOW, CREAM_PAPER, INK, PAPER_BG


class ComicCard(QFrame):
    """A crisp paper-white card with a solid comic ink border and offset shadow."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        fill_color: str = PAPER_BG,
        shadow_offset: int = 4,
        radius: int = 12,
    ) -> None:
        super().__init__(parent)
        self._fill_color = QColor(fill_color)
        self._shadow_offset = shadow_offset
        self._radius = radius
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setContentsMargins(2, 2, 2 + shadow_offset, 2 + shadow_offset)

    def set_fill_color(self, color: str) -> None:
        self._fill_color = QColor(color)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        s = float(self._shadow_offset)
        w = max(10.0, float(self.width()) - s - 2.0)
        h = max(10.0, float(self.height()) - s - 2.0)

        # Offset comic drop shadow
        shadow_rect = QRectF(1.0 + s, 1.0 + s, w, h)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(INK))
        painter.drawRoundedRect(shadow_rect, self._radius, self._radius)

        # Card body
        body_rect = QRectF(1.0, 1.0, w, h)
        painter.setBrush(self._fill_color)
        painter.setPen(QPen(QColor(INK), 2.2))
        painter.drawRoundedRect(body_rect, self._radius, self._radius)


class ComicCheckBox(QAbstractButton):
    """Hand-drawn comic tick box with >= 28px hit target and vibrant fill."""

    toggled_state = Signal(bool)

    def __init__(
        self,
        checked: bool = False,
        accent_color: str = ACCENT_YELLOW,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._accent = QColor(accent_color)
        self._hovered = False
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(32, 32)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.toggled.connect(self.toggled_state.emit)

    def set_accent_color(self, color: str) -> None:
        self._accent = QColor(color)
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(32, 32)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # Outer 24x24 box inside 32x32 ergonomic hit area
        box = QRectF(3.0, 3.0, 23.0, 23.0)

        # Mini comic shadow
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(INK))
        painter.drawRoundedRect(box.translated(2.5, 2.5), 6.0, 6.0)

        # Fill
        if self.isChecked():
            fill = self._accent
        elif self._hovered or self.hasFocus():
            fill = QColor(CREAM_PAPER)
        else:
            fill = QColor(PAPER_BG)

        painter.setBrush(QBrush(fill))
        painter.setPen(QPen(QColor(INK), 2.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawRoundedRect(box, 6.0, 6.0)

        # Bold comic checkmark
        if self.isChecked():
            path = QPainterPath()
            path.moveTo(QPointF(box.left() + 5.0, box.center().y() + 0.5))
            path.lineTo(QPointF(box.center().x() - 1.5, box.bottom() - 5.5))
            path.lineTo(QPointF(box.right() - 4.5, box.top() + 5.5))
            pen = QPen(
                QColor(INK),
                3.2,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)


class ComicPill(QLabel):
    """Compact ink-outlined badge pill for time slots, streaks, or status."""

    def __init__(
        self,
        text: str = "",
        bg_color: str = CREAM_PAPER,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(text, parent)
        self._bg_color = bg_color
        self._apply_style()

    def set_badge_color(self, color: str) -> None:
        self._bg_color = color
        self._apply_style()

    def _apply_style(self) -> None:
        self.setStyleSheet(
            f"""
            QLabel {{
                background-color: {self._bg_color};
                color: {INK};
                border: 2px solid {INK};
                border-radius: 9px;
                padding: 2px 8px;
                font-size: 12px;
                font-weight: 700;
            }}
            """
        )


def create_app_icon(size: int = 64) -> QIcon:
    """Paint a crisp comic-notebook checkmark QIcon programmatically."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    pad = size * 0.1
    shadow_shift = size * 0.08
    w = size - 2 * pad - shadow_shift
    h = size - 2 * pad - shadow_shift

    # Comic shadow
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(INK))
    painter.drawRoundedRect(QRectF(pad + shadow_shift, pad + shadow_shift, w, h), size * 0.16, size * 0.16)

    # White notebook card
    body = QRectF(pad, pad, w, h)
    painter.setBrush(QColor(PAPER_BG))
    painter.setPen(QPen(QColor(INK), max(2.0, size * 0.06)))
    painter.drawRoundedRect(body, size * 0.16, size * 0.16)

    # Yellow top header band
    header = QRectF(body.left(), body.top(), body.width(), body.height() * 0.28)
    painter.setBrush(QColor(ACCENT_YELLOW))
    painter.drawRoundedRect(header, size * 0.12, size * 0.12)

    # Big checkmark
    path = QPainterPath()
    path.moveTo(body.left() + body.width() * 0.24, body.top() + body.height() * 0.60)
    path.lineTo(body.left() + body.width() * 0.44, body.top() + body.height() * 0.78)
    path.lineTo(body.left() + body.width() * 0.78, body.top() + body.height() * 0.42)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(
        QPen(
            QColor(INK),
            max(2.5, size * 0.09),
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    painter.drawPath(path)
    painter.end()

    return QIcon(pixmap)
