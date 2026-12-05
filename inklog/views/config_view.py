"""Schedule Configurator view and item editor dialog for InkLog."""

from __future__ import annotations

from datetime import date
from typing import Optional

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from inklog.db import BADGE_COLORS, InkLogDB, ScheduleItem, parse_hhmm
from inklog.theme import ACCENT_YELLOW, CREAM_PAPER, INK, INK_MUTED, PAPER_BG
from inklog.widgets import ComicCard, ComicPill

DAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

RECURRENCE_OPTIONS = [
    ("daily", "Every Day (Infinite)"),
    ("weekdays", "Weekdays (Mon - Fri)"),
    ("weekends", "Weekends (Sat - Sun)"),
    ("custom_days", "Custom Days of Week"),
    ("once", "Single Date Only"),
]


class ScheduleItemDialog(QDialog):
    """Comic modal dialog to create or edit a recurring schedule item."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        existing: Optional[ScheduleItem] = None,
        default_date: Optional[date] = None,
    ) -> None:
        super().__init__(parent)
        self._existing = existing
        self._selected_color = existing.color_badge if existing else BADGE_COLORS[0]

        self.setWindowTitle("Edit Schedule Item" if existing else "New Schedule Item")
        self.setMinimumWidth(460)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(12)

        heading = QLabel("Edit Schedule Item" if existing else "Create Schedule Item")
        heading.setStyleSheet("font-size: 20px; font-weight: 800;")
        root.addWidget(heading)

        form = QFormLayout()
        form.setSpacing(10)

        self.title_input = QLineEdit(existing.title if existing else "")
        self.title_input.setPlaceholderText("e.g., Morning Workout, Study DSA, Journal...")
        form.addRow("Task Name *", self.title_input)

        self.time_input = QLineEdit(existing.time_slot if existing else "")
        self.time_input.setPlaceholderText("Optional HH:MM (e.g. 07:30) or leave blank")
        self.time_input.textChanged.connect(self._update_reminder_controls)
        form.addRow("Time Slot", self.time_input)

        rem_row = QWidget()
        rem_l = QHBoxLayout(rem_row)
        rem_l.setContentsMargins(0, 0, 0, 0)
        rem_l.setSpacing(8)
        self.reminder_check = QCheckBox("Notify me")
        self.reminder_check.setChecked(existing.reminder_enabled if existing else False)
        self.reminder_check.toggled.connect(self._update_reminder_controls)
        rem_l.addWidget(self.reminder_check)

        self.reminder_offset_combo = QComboBox()
        for mins, label in (
            (0, "At exact time"),
            (5, "5 min before"),
            (10, "10 min before"),
            (15, "15 min before"),
            (30, "30 min before"),
        ):
            self.reminder_offset_combo.addItem(label, mins)
        if existing:
            oidx = self.reminder_offset_combo.findData(existing.reminder_offset_min)
            if oidx >= 0:
                self.reminder_offset_combo.setCurrentIndex(oidx)
        rem_l.addWidget(self.reminder_offset_combo, 1)
        form.addRow("Reminder", rem_row)

        self.recurrence_combo = QComboBox()
        for key, label in RECURRENCE_OPTIONS:
            self.recurrence_combo.addItem(label, key)
        if existing:
            idx = self.recurrence_combo.findData(existing.recurrence_type)
            if idx >= 0:
                self.recurrence_combo.setCurrentIndex(idx)
        self.recurrence_combo.currentIndexChanged.connect(self._update_custom_days_visibility)
        form.addRow("Repeat", self.recurrence_combo)

        self.days_container = QWidget()
        days_layout = QHBoxLayout(self.days_container)
        days_layout.setContentsMargins(0, 0, 0, 0)
        days_layout.setSpacing(6)
        self.day_buttons: list[QPushButton] = []
        active_days = set(existing.recurrence_days) if existing else {0, 1, 2, 3, 4}
        for i, day_name in enumerate(DAY_LABELS):
            btn = QPushButton(day_name)
            btn.setCheckable(True)
            btn.setChecked(i in active_days)
            btn.setProperty("comicTab", True)
            btn.setMinimumWidth(46)
            days_layout.addWidget(btn)
            self.day_buttons.append(btn)
        form.addRow("Days", self.days_container)

        start_d = (
            date.fromisoformat(existing.start_date)
            if existing
            else (default_date or date.today())
        )
        self.start_date_edit = QDateEdit(QDate(start_d.year, start_d.month, start_d.day))
        self.start_date_edit.setCalendarPopup(True)
        self.start_date_edit.setDisplayFormat("yyyy-MM-dd")
        form.addRow("Starts On", self.start_date_edit)

        end_row = QWidget()
        end_layout = QHBoxLayout(end_row)
        end_layout.setContentsMargins(0, 0, 0, 0)
        end_layout.setSpacing(10)
        self.infinite_check = QCheckBox("Infinite (No End Date)")
        self.infinite_check.setChecked(existing is None or existing.end_date is None)
        self.infinite_check.toggled.connect(self._on_infinite_toggled)
        end_layout.addWidget(self.infinite_check)

        end_d = (
            date.fromisoformat(existing.end_date)
            if existing and existing.end_date
            else start_d
        )
        self.end_date_edit = QDateEdit(QDate(end_d.year, end_d.month, end_d.day))
        self.end_date_edit.setCalendarPopup(True)
        self.end_date_edit.setDisplayFormat("yyyy-MM-dd")
        end_layout.addWidget(self.end_date_edit)
        form.addRow("Duration", end_row)

        color_row = QWidget()
        color_layout = QHBoxLayout(color_row)
        color_layout.setContentsMargins(0, 0, 0, 0)
        color_layout.setSpacing(8)
        self.color_buttons: list[tuple[str, QPushButton]] = []
        for color in BADGE_COLORS:
            btn = QPushButton("")
            btn.setFixedSize(32, 32)
            btn.setCheckable(True)
            btn.setChecked(color.lower() == self._selected_color.lower())
            btn.clicked.connect(lambda _=False, c=color: self._pick_color(c))
            color_layout.addWidget(btn)
            self.color_buttons.append((color, btn))
        color_layout.addStretch(1)
        form.addRow("Badge Color", color_row)

        root.addLayout(form)

        actions = QHBoxLayout()
        actions.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Save Item")
        save_btn.setProperty("comicVariant", "primary")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._validate_and_accept)
        actions.addWidget(cancel_btn)
        actions.addWidget(save_btn)
        root.addLayout(actions)

        self._refresh_color_buttons()
        self._update_custom_days_visibility()
        self._on_infinite_toggled(self.infinite_check.isChecked())
        self._update_reminder_controls()

    def _pick_color(self, color: str) -> None:
        self._selected_color = color
        self._refresh_color_buttons()

    def _refresh_color_buttons(self) -> None:
        for color, btn in self.color_buttons:
            selected = color.lower() == self._selected_color.lower()
            btn.setChecked(selected)
            border = f"3.5px solid {INK}" if selected else f"2px solid {INK}"
            btn.setStyleSheet(
                f"background-color: {color}; border: {border}; border-radius: 16px;"
            )
            btn.setText("✓" if selected else "")

    def _update_custom_days_visibility(self) -> None:
        rtype = self.recurrence_combo.currentData()
        self.days_container.setVisible(rtype == "custom_days")
        self.infinite_check.setEnabled(rtype != "once")
        if rtype == "once":
            self.end_date_edit.setEnabled(False)
        else:
            self.end_date_edit.setEnabled(not self.infinite_check.isChecked())

    def _update_reminder_controls(self) -> None:
        has_time = bool(self.time_input.text().strip())
        self.reminder_check.setEnabled(has_time)
        self.reminder_offset_combo.setEnabled(has_time and self.reminder_check.isChecked())

    def _on_infinite_toggled(self, checked: bool) -> None:
        rtype = self.recurrence_combo.currentData()
        self.end_date_edit.setEnabled((not checked) and rtype != "once")

    def _validate_and_accept(self) -> None:
        if not self.title_input.text().strip():
            QMessageBox.warning(self, "Missing Title", "Please give your schedule item a name.")
            self.title_input.setFocus()
            return
        rtype = self.recurrence_combo.currentData()
        if rtype == "custom_days" and not any(b.isChecked() for b in self.day_buttons):
            QMessageBox.warning(self, "Pick Days", "Select at least one day of the week.")
            return
        if not self.infinite_check.isChecked() and rtype != "once":
            if self.end_date_edit.date() < self.start_date_edit.date():
                QMessageBox.warning(
                    self, "Invalid Date Range", "End date cannot be earlier than start date."
                )
                return
        if self.reminder_check.isChecked():
            try:
                parse_hhmm(self.time_input.text())
            except ValueError:
                QMessageBox.warning(
                    self,
                    "Invalid Time Slot",
                    "To enable a reminder, enter Time Slot in 24-hour HH:MM format (e.g. 07:30).",
                )
                self.time_input.setFocus()
                return
        self.accept()

    def result_payload(self) -> dict:
        """Return validated form values ready for InkLogDB."""
        rtype = str(self.recurrence_combo.currentData())
        q_start = self.start_date_edit.date()
        start_str = f"{q_start.year():04d}-{q_start.month():02d}-{q_start.day():02d}"
        end_str: Optional[str] = None
        if rtype != "once" and not self.infinite_check.isChecked():
            q_end = self.end_date_edit.date()
            end_str = f"{q_end.year():04d}-{q_end.month():02d}-{q_end.day():02d}"
        days = [i for i, b in enumerate(self.day_buttons) if b.isChecked()]
        return {
            "title": self.title_input.text().strip(),
            "time_slot": self.time_input.text().strip(),
            "recurrence_type": rtype,
            "recurrence_days": days,
            "start_date": start_str,
            "end_date": end_str,
            "color_badge": self._selected_color,
            "reminder_enabled": bool(self.time_input.text().strip()) and self.reminder_check.isChecked(),
            "reminder_offset_min": int(self.reminder_offset_combo.currentData()),
        }


class ConfigView(QWidget):
    """Full-page configurator to create, edit, reorder, and pause schedule items."""

    schedule_changed = Signal()

    def __init__(self, db: InkLogDB, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 16)
        root.setSpacing(12)

        header_row = QHBoxLayout()
        title_box = QVBoxLayout()
        title_lbl = QLabel("Configure Your Infinite Schedule")
        title_lbl.setStyleSheet("font-size: 20px; font-weight: 800;")
        sub_lbl = QLabel(
            "Create tasks once — InkLog automatically generates tick boxes for them every matching day forever."
        )
        sub_lbl.setStyleSheet(f"color: {INK_MUTED}; font-size: 13px;")
        title_box.addWidget(title_lbl)
        title_box.addWidget(sub_lbl)
        header_row.addLayout(title_box)
        header_row.addStretch(1)

        add_btn = QPushButton("+ New Schedule Item")
        add_btn.setProperty("comicVariant", "primary")
        add_btn.clicked.connect(self.open_new_dialog)
        header_row.addWidget(add_btn)
        root.addLayout(header_row)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self._list_host = QWidget()
        self._list_layout = QVBoxLayout(self._list_host)
        self._list_layout.setContentsMargins(2, 2, 8, 8)
        self._list_layout.setSpacing(10)
        scroll.setWidget(self._list_host)
        root.addWidget(scroll, 1)

        self.refresh()

    def open_new_dialog(self, default_date: Optional[date] = None) -> None:
        dlg = ScheduleItemDialog(self, default_date=default_date)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.result_payload()
            self.db.create_schedule_item(**data)
            self.refresh()
            self.schedule_changed.emit()

    def _open_edit_dialog(self, item: ScheduleItem) -> None:
        dlg = ScheduleItemDialog(self, existing=item)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.result_payload()
            self.db.update_schedule_item(item.id, **data)
            self.refresh()
            self.schedule_changed.emit()

    def _toggle_active(self, item: ScheduleItem) -> None:
        self.db.update_schedule_item(item.id, is_active=not item.is_active)
        self.refresh()
        self.schedule_changed.emit()

    def _delete_item(self, item: ScheduleItem) -> None:
        reply = QMessageBox.question(
            self,
            "Delete Schedule Item",
            f"Delete '{item.title}' and all its check history? (You can pause it instead to keep history.)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.db.delete_schedule_item(item.id)
            self.refresh()
            self.schedule_changed.emit()

    def _move_item(self, items: list[ScheduleItem], index: int, delta: int) -> None:
        target = index + delta
        if target < 0 or target >= len(items):
            return
        ids = [it.id for it in items]
        ids[index], ids[target] = ids[target], ids[index]
        self.db.reorder_schedule_items(ids)
        self.refresh()
        self.schedule_changed.emit()

    @staticmethod
    def _format_recurrence(item: ScheduleItem) -> str:
        if item.recurrence_type == "daily":
            base = "Every day"
        elif item.recurrence_type == "weekdays":
            base = "Weekdays"
        elif item.recurrence_type == "weekends":
            base = "Weekends"
        elif item.recurrence_type == "custom_days":
            base = ", ".join(DAY_LABELS[d] for d in item.recurrence_days) or "Custom"
        else:
            base = f"Once ({item.start_date})"
        if item.end_date:
            return f"{base} • {item.start_date} → {item.end_date}"
        if item.recurrence_type != "once":
            return f"{base} • ∞ Forever (from {item.start_date})"
        return base

    def refresh(self) -> None:
        while self._list_layout.count():
            child = self._list_layout.takeAt(0)
            w = child.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        items = self.db.list_schedule_items(include_inactive=True)
        if not items:
            empty = ComicCard(fill_color=CREAM_PAPER)
            el = QVBoxLayout(empty)
            el.setContentsMargins(20, 20, 20, 20)
            msg = QLabel("No schedule items yet! Click '+ New Schedule Item' above to build your routine.")
            msg.setWordWrap(True)
            msg.setStyleSheet("font-size: 15px; font-weight: 700;")
            el.addWidget(msg)
            self._list_layout.addWidget(empty)
            self._list_layout.addStretch(1)
            return

        for idx, item in enumerate(items):
            card = ComicCard(fill_color=PAPER_BG if item.is_active else "#F4F4F5")
            row = QHBoxLayout(card)
            row.setContentsMargins(14, 10, 14, 10)
            row.setSpacing(10)

            swatch = QLabel(" ")
            swatch.setFixedSize(16, 36)
            swatch.setStyleSheet(
                f"background-color: {item.color_badge}; border: 2px solid {INK}; border-radius: 6px;"
            )
            row.addWidget(swatch)

            info = QVBoxLayout()
            info.setSpacing(4)
            top_line = QHBoxLayout()
            top_line.setSpacing(8)
            if item.time_slot:
                top_line.addWidget(ComicPill(item.time_slot, item.color_badge))
            if item.reminder_enabled and item.time_slot:
                off_txt = (
                    f"🔔 -{item.reminder_offset_min}m"
                    if item.reminder_offset_min > 0
                    else "🔔 On time"
                )
                top_line.addWidget(ComicPill(off_txt, ACCENT_YELLOW))
            name_lbl = QLabel(item.title)
            name_lbl.setStyleSheet(
                f"font-size: 15px; font-weight: 800; {'color: #71717A;' if not item.is_active else ''}"
            )
            top_line.addWidget(name_lbl)
            if not item.is_active:
                top_line.addWidget(ComicPill("Paused", "#E4E4E7"))
            top_line.addStretch(1)
            info.addLayout(top_line)

            meta_lbl = QLabel(self._format_recurrence(item))
            meta_lbl.setStyleSheet(f"color: {INK_MUTED}; font-size: 12px;")
            info.addWidget(meta_lbl)
            row.addLayout(info, 1)

            up_btn = QPushButton("↑")
            up_btn.setFixedWidth(36)
            up_btn.setProperty("compactIcon", True)
            up_btn.setToolTip("Move up")
            up_btn.setEnabled(idx > 0)
            up_btn.clicked.connect(lambda _=False, i=idx, arr=items: self._move_item(arr, i, -1))
            row.addWidget(up_btn)

            down_btn = QPushButton("↓")
            down_btn.setFixedWidth(36)
            down_btn.setProperty("compactIcon", True)
            down_btn.setToolTip("Move down")
            down_btn.setEnabled(idx < len(items) - 1)
            down_btn.clicked.connect(lambda _=False, i=idx, arr=items: self._move_item(arr, i, 1))
            row.addWidget(down_btn)

            edit_btn = QPushButton("Edit")
            edit_btn.setProperty("comicVariant", "mint")
            edit_btn.clicked.connect(lambda _=False, it=item: self._open_edit_dialog(it))
            row.addWidget(edit_btn)

            pause_btn = QPushButton("Resume" if not item.is_active else "Pause")
            pause_btn.clicked.connect(lambda _=False, it=item: self._toggle_active(it))
            row.addWidget(pause_btn)

            del_btn = QPushButton("Delete")
            del_btn.setProperty("comicVariant", "danger")
            del_btn.clicked.connect(lambda _=False, it=item: self._delete_item(it))
            row.addWidget(del_btn)

            self._list_layout.addWidget(card)

        self._list_layout.addStretch(1)
