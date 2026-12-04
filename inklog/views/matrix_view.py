"""Infinite Notion-style Matrix / Calendar Grid view for InkLog."""

from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDateEdit,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from inklog.db import InkLogDB
from inklog.theme import ACCENT_MINT, ACCENT_YELLOW, CREAM_PAPER, INK, INK_MUTED, PAPER_BG
from inklog.widgets import ComicCard, ComicCheckBox


class MatrixView(QWidget):
    """Infinite date-by-habit grid to inspect and toggle any date forever."""

    open_date_requested = Signal(object)
    data_changed = Signal()

    def __init__(self, db: InkLogDB, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.window_days = 21
        self.window_start: date = date.today() - timedelta(days=10)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 16)
        root.setSpacing(12)

        bar = ComicCard(fill_color=CREAM_PAPER, shadow_offset=3, radius=12)
        bar_l = QHBoxLayout(bar)
        bar_l.setContentsMargins(12, 8, 12, 8)
        bar_l.setSpacing(8)

        title = QLabel("Infinite Matrix")
        title.setStyleSheet("font-size: 18px; font-weight: 800;")
        bar_l.addWidget(title)

        earlier_btn = QPushButton("← Earlier 21d")
        earlier_btn.clicked.connect(lambda: self.shift_window(-21))
        bar_l.addWidget(earlier_btn)

        week_prev_btn = QPushButton("← 7d")
        week_prev_btn.clicked.connect(lambda: self.shift_window(-7))
        bar_l.addWidget(week_prev_btn)

        today_btn = QPushButton("Center Today")
        today_btn.setProperty("comicVariant", "primary")
        today_btn.clicked.connect(self.center_on_today)
        bar_l.addWidget(today_btn)

        week_next_btn = QPushButton("7d →")
        week_next_btn.clicked.connect(lambda: self.shift_window(7))
        bar_l.addWidget(week_next_btn)

        later_btn = QPushButton("Future 21d →")
        later_btn.clicked.connect(lambda: self.shift_window(21))
        bar_l.addWidget(later_btn)

        self.jump_picker = QDateEdit()
        self.jump_picker.setCalendarPopup(True)
        self.jump_picker.setDisplayFormat("yyyy-MM-dd")
        self.jump_picker.setMinimumWidth(134)
        self.jump_picker.setDate(QDate.currentDate())
        self.jump_picker.dateChanged.connect(self._on_jump_date)
        bar_l.addWidget(self.jump_picker)

        bar_l.addStretch(1)

        self.range_lbl = QLabel("")
        self.range_lbl.setStyleSheet(f"color: {INK_MUTED}; font-size: 12px; font-weight: 700;")
        bar_l.addWidget(self.range_lbl)

        root.addWidget(bar)

        self.table = QTableWidget()
        self.table.setAlternatingRowColors(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.cellClicked.connect(self._on_cell_clicked)
        root.addWidget(self.table, 1)

        hint = QLabel("Tip: Click any checkbox to mark/unmark across any past or future date. Click a date on the left to open its Daily Notes.")
        hint.setStyleSheet(f"color: {INK_MUTED}; font-size: 12px;")
        root.addWidget(hint)

        self.refresh()

    def shift_window(self, delta_days: int) -> None:
        self.window_start += timedelta(days=delta_days)
        self.refresh()

    def center_on_today(self) -> None:
        self.window_start = date.today() - timedelta(days=10)
        self.refresh()

    def _on_jump_date(self, qdate: QDate) -> None:
        target = date(qdate.year(), qdate.month(), qdate.day())
        self.window_start = target - timedelta(days=10)
        self.refresh()

    def _on_cell_clicked(self, row: int, col: int) -> None:
        if col == 0:
            item = self.table.item(row, 0)
            if item is not None:
                d_str = item.data(Qt.ItemDataRole.UserRole)
                if d_str:
                    self.open_date_requested.emit(date.fromisoformat(str(d_str)))

    def refresh(self) -> None:
        dates, items, cell_map, noted_dates = self.db.get_matrix_slice(
            self.window_start, self.window_days, include_inactive=False
        )
        end_date = dates[-1] if dates else self.window_start
        self.range_lbl.setText(f"{self.window_start.isoformat()} → {end_date.isoformat()}")

        self.table.clear()
        self.table.setRowCount(len(dates))
        self.table.setColumnCount(1 + len(items))

        headers = ["Date (Click to Open)"]
        for it in items:
            streak = self.db.get_item_streak(it.id)
            slot = f"[{it.time_slot}] " if it.time_slot else ""
            streak_txt = f" 🔥{streak}" if streak > 0 else ""
            headers.append(f"{slot}{it.title}{streak_txt}")
        self.table.setHorizontalHeaderLabels(headers)

        today = date.today()
        for r_idx, d in enumerate(dates):
            d_str = d.isoformat()
            is_today = d == today
            has_note = d_str in noted_dates
            prefix = "★ " if is_today else ""
            note_icon = " 📝" if has_note else ""
            date_label = f"{prefix}{d.strftime('%a %b %d, %Y')}{note_icon}"

            date_cell = QTableWidgetItem(date_label)
            date_cell.setData(Qt.ItemDataRole.UserRole, d_str)
            font = date_cell.font()
            font.setBold(is_today or has_note)
            date_cell.setFont(font)
            if is_today:
                date_cell.setBackground(QColor(ACCENT_YELLOW))
            elif d.weekday() >= 5:
                date_cell.setBackground(QColor(CREAM_PAPER))
            else:
                date_cell.setBackground(QColor(PAPER_BG))
            self.table.setItem(r_idx, 0, date_cell)
            self.table.setRowHeight(r_idx, 42)

            for c_idx, it in enumerate(items, start=1):
                if it.applies_to(d):
                    checked, has_task_note = cell_map.get((it.id, d_str), (False, False))
                    holder = QWidget()
                    holder.setStyleSheet(
                        f"background-color: {'#FFF6C2' if is_today else PAPER_BG};"
                    )
                    hl = QHBoxLayout(holder)
                    hl.setContentsMargins(6, 2, 6, 2)
                    hl.setAlignment(Qt.AlignmentFlag.AlignCenter)

                    cb = ComicCheckBox(checked=checked, accent_color=it.color_badge)
                    cb.toggled_state.connect(
                        lambda chk, iid=it.id, ds=d_str: self._toggle_matrix_cell(iid, ds, chk)
                    )
                    hl.addWidget(cb)
                    if has_task_note:
                        dot = QLabel("•")
                        dot.setToolTip("Has task note")
                        dot.setStyleSheet(f"color: {INK}; font-size: 18px; font-weight: 900; background: transparent;")
                        hl.addWidget(dot)
                    self.table.setCellWidget(r_idx, c_idx, holder)
                else:
                    dash = QTableWidgetItem("—")
                    dash.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    dash.setForeground(QColor(INK_MUTED))
                    if is_today:
                        dash.setBackground(QColor("#FFF6C2"))
                    self.table.setItem(r_idx, c_idx, dash)

        self.table.setColumnWidth(0, 210)
        for c_idx in range(1, 1 + len(items)):
            self.table.setColumnWidth(c_idx, max(130, self.table.columnWidth(c_idx)))

    def _toggle_matrix_cell(self, item_id: int, date_str: str, checked: bool) -> None:
        self.db.set_check_state(item_id, date_str, checked)
        self.data_changed.emit()
