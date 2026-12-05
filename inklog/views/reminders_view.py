"""Standalone Reminders view and creation dialog for InkLog."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Optional

from PySide6.QtCore import QDate, Signal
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
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from inklog.db import InkLogDB, Reminder, parse_hhmm
from inklog.theme import ACCENT_MINT, ACCENT_YELLOW, CREAM_PAPER, INK_MUTED, PAPER_BG
from inklog.views.config_view import DAY_LABELS
from inklog.widgets import ComicCard, ComicPill

REMINDER_RECURRENCE_OPTIONS = [
    ("once", "Once (Specific Date)"),
    ("daily", "Every Day"),
    ("weekdays", "Weekdays (Mon - Fri)"),
    ("weekends", "Weekends (Sat - Sun)"),
    ("custom_days", "Custom Days of Week"),
]


class ReminderDialog(QDialog):
    """Comic modal dialog to create or edit a standalone reminder."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        existing: Optional[Reminder] = None,
    ) -> None:
        super().__init__(parent)
        self._existing = existing
        self.setWindowTitle("Edit Reminder" if existing else "New Reminder")
        self.setMinimumWidth(460)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(12)

        heading = QLabel("Edit Reminder" if existing else "Create Desktop Reminder")
        heading.setStyleSheet("font-size: 20px; font-weight: 800;")
        root.addWidget(heading)

        form = QFormLayout()
        form.setSpacing(10)

        self.title_input = QLineEdit(existing.title if existing else "")
        self.title_input.setPlaceholderText("e.g., Call Mom, Take vitamins, Join meeting...")
        form.addRow("Remind Me *", self.title_input)

        default_dt = datetime.now() + timedelta(minutes=15)
        start_d = (
            date.fromisoformat(existing.remind_date)
            if existing
            else default_dt.date()
        )
        self.date_edit = QDateEdit(QDate(start_d.year, start_d.month, start_d.day))
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setMinimumWidth(134)
        form.addRow("Date", self.date_edit)

        time_row = QWidget()
        time_l = QHBoxLayout(time_row)
        time_l.setContentsMargins(0, 0, 0, 0)
        time_l.setSpacing(6)
        self.time_input = QLineEdit(
            existing.remind_time if existing else default_dt.strftime("%H:%M")
        )
        self.time_input.setPlaceholderText("HH:MM (24-hour, e.g. 19:30)")
        self.time_input.setFixedWidth(110)
        time_l.addWidget(self.time_input)

        for label, mins in (("+10m", 10), ("+30m", 30), ("+1h", 60)):
            quick_btn = QPushButton(label)
            quick_btn.setProperty("compactIcon", True)
            quick_btn.clicked.connect(lambda _=False, m=mins: self._bump_time(m))
            time_l.addWidget(quick_btn)
        time_l.addStretch(1)
        form.addRow("Time (24h) *", time_row)

        self.recurrence_combo = QComboBox()
        for key, label in REMINDER_RECURRENCE_OPTIONS:
            self.recurrence_combo.addItem(label, key)
        if existing:
            idx = self.recurrence_combo.findData(existing.recurrence_type)
            if idx >= 0:
                self.recurrence_combo.setCurrentIndex(idx)
        self.recurrence_combo.currentIndexChanged.connect(self._update_custom_days)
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
            btn.setProperty("compactIcon", True)
            btn.setMinimumWidth(46)
            days_layout.addWidget(btn)
            self.day_buttons.append(btn)
        form.addRow("Days", self.days_container)

        self.notes_input = QPlainTextEdit(existing.notes if existing else "")
        self.notes_input.setPlaceholderText("Optional details shown in the notification...")
        self.notes_input.setFixedHeight(72)
        form.addRow("Details", self.notes_input)

        self.sound_check = QCheckBox("Play gentle notification chime")
        self.sound_check.setChecked(existing.sound_enabled if existing else True)
        form.addRow("Sound", self.sound_check)

        root.addLayout(form)

        actions = QHBoxLayout()
        actions.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Save Reminder")
        save_btn.setProperty("comicVariant", "primary")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._validate_and_accept)
        actions.addWidget(cancel_btn)
        actions.addWidget(save_btn)
        root.addLayout(actions)

        self._update_custom_days()

    def _bump_time(self, minutes: int) -> None:
        target = datetime.now() + timedelta(minutes=minutes)
        self.date_edit.setDate(QDate(target.year, target.month, target.day))
        self.time_input.setText(target.strftime("%H:%M"))

    def _update_custom_days(self) -> None:
        self.days_container.setVisible(self.recurrence_combo.currentData() == "custom_days")

    def _validate_and_accept(self) -> None:
        if not self.title_input.text().strip():
            QMessageBox.warning(self, "Missing Title", "Please enter a reminder title.")
            self.title_input.setFocus()
            return
        try:
            parse_hhmm(self.time_input.text())
        except ValueError:
            QMessageBox.warning(
                self, "Invalid Time", "Please enter a valid 24-hour time like 09:30 or 19:45."
            )
            self.time_input.setFocus()
            return
        if self.recurrence_combo.currentData() == "custom_days" and not any(
            b.isChecked() for b in self.day_buttons
        ):
            QMessageBox.warning(self, "Pick Days", "Select at least one day of the week.")
            return
        self.accept()

    def result_payload(self) -> dict:
        q_d = self.date_edit.date()
        d_str = f"{q_d.year():04d}-{q_d.month():02d}-{q_d.day():02d}"
        t_str = parse_hhmm(self.time_input.text()).strftime("%H:%M")
        return {
            "title": self.title_input.text().strip(),
            "remind_date": d_str,
            "remind_time": t_str,
            "recurrence_type": str(self.recurrence_combo.currentData()),
            "recurrence_days": [i for i, b in enumerate(self.day_buttons) if b.isChecked()],
            "notes": self.notes_input.toPlainText().strip(),
            "sound_enabled": self.sound_check.isChecked(),
        }


class RemindersView(QWidget):
    """Manage standalone reminders and inspect schedule-linked notifications."""

    test_notify_requested = Signal(int)
    reminders_changed = Signal()

    def __init__(self, db: InkLogDB, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 16)
        root.setSpacing(12)

        hdr = QHBoxLayout()
        tbox = QVBoxLayout()
        title = QLabel("Desktop Reminders")
        title.setStyleSheet("font-size: 20px; font-weight: 800;")
        self.sub_lbl = QLabel("")
        self.sub_lbl.setStyleSheet(f"color: {INK_MUTED}; font-size: 13px;")
        tbox.addWidget(title)
        tbox.addWidget(self.sub_lbl)
        hdr.addLayout(tbox)
        hdr.addStretch(1)

        add_btn = QPushButton("+ New Reminder")
        add_btn.setProperty("comicVariant", "primary")
        add_btn.clicked.connect(self.open_new_dialog)
        hdr.addWidget(add_btn)
        root.addLayout(hdr)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self._list_host = QWidget()
        self._list_layout = QVBoxLayout(self._list_host)
        self._list_layout.setContentsMargins(2, 2, 8, 8)
        self._list_layout.setSpacing(10)
        scroll.setWidget(self._list_host)
        root.addWidget(scroll, 1)

        self.refresh()

    def open_new_dialog(self) -> None:
        dlg = ReminderDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.db.create_reminder(**dlg.result_payload())
            self.refresh()
            self.reminders_changed.emit()

    def _open_edit_dialog(self, rem: Reminder) -> None:
        dlg = ReminderDialog(self, existing=rem)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.db.update_reminder(rem.id, **dlg.result_payload())
            self.refresh()
            self.reminders_changed.emit()

    def _toggle_active(self, rem: Reminder) -> None:
        self.db.update_reminder(rem.id, is_active=not rem.is_active)
        self.refresh()
        self.reminders_changed.emit()

    def _delete_reminder(self, rem: Reminder) -> None:
        reply = QMessageBox.question(
            self,
            "Delete Reminder",
            f"Delete reminder '{rem.title}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.db.delete_reminder(rem.id)
            self.refresh()
            self.reminders_changed.emit()

    @staticmethod
    def _format_meta(rem: Reminder) -> str:
        if rem.recurrence_type == "once":
            base = f"Once on {rem.remind_date}"
        elif rem.recurrence_type == "daily":
            base = f"Every day (from {rem.remind_date})"
        elif rem.recurrence_type == "weekdays":
            base = f"Weekdays (from {rem.remind_date})"
        elif rem.recurrence_type == "weekends":
            base = f"Weekends (from {rem.remind_date})"
        else:
            days = ", ".join(DAY_LABELS[d] for d in rem.recurrence_days) or "Custom"
            base = f"{days} (from {rem.remind_date})"
        if rem.notes:
            return f"{base} • {rem.notes}"
        return base

    def refresh(self) -> None:
        linked_count = sum(
            1
            for it in self.db.list_schedule_items(include_inactive=False)
            if it.reminder_enabled and it.time_slot
        )
        verb = "has" if linked_count == 1 else "have"
        self.sub_lbl.setText(
            f"Pop-up KDE notifications with Mark Done & Snooze 10m • "
            f"{linked_count} timed schedule item{'s' if linked_count != 1 else ''} also {verb} auto-reminders enabled."
        )

        while self._list_layout.count():
            child = self._list_layout.takeAt(0)
            w = child.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        reminders = self.db.list_reminders(include_inactive=True)
        if not reminders:
            empty = ComicCard(fill_color=CREAM_PAPER)
            el = QVBoxLayout(empty)
            el.setContentsMargins(20, 20, 20, 20)
            msg = QLabel(
                "No standalone reminders yet! Click '+ New Reminder' above, or enable reminders on any timed item in Configure Schedule."
            )
            msg.setWordWrap(True)
            msg.setStyleSheet("font-size: 14px; font-weight: 700;")
            el.addWidget(msg)
            self._list_layout.addWidget(empty)
            self._list_layout.addStretch(1)
            return

        for rem in reminders:
            card = ComicCard(fill_color=PAPER_BG if rem.is_active else "#F4F4F5")
            row = QHBoxLayout(card)
            row.setContentsMargins(14, 10, 14, 10)
            row.setSpacing(10)

            row.addWidget(
                ComicPill(
                    f"⏰ {rem.remind_time}",
                    ACCENT_YELLOW if rem.is_active else "#E4E4E7",
                )
            )

            info = QVBoxLayout()
            info.setSpacing(3)
            top = QHBoxLayout()
            top.setSpacing(8)
            name = QLabel(rem.title)
            name.setStyleSheet(
                f"font-size: 15px; font-weight: 800; {'color: #71717A;' if not rem.is_active else ''}"
            )
            top.addWidget(name)
            if not rem.is_active:
                top.addWidget(ComicPill("Completed / Paused", "#E4E4E7"))
            top.addStretch(1)
            info.addLayout(top)

            meta = QLabel(self._format_meta(rem))
            meta.setWordWrap(True)
            meta.setStyleSheet(f"color: {INK_MUTED}; font-size: 12px;")
            info.addWidget(meta)
            row.addLayout(info, 1)

            test_btn = QPushButton("Test")
            test_btn.setToolTip("Send a test desktop notification now")
            test_btn.clicked.connect(lambda _=False, rid=rem.id: self.test_notify_requested.emit(rid))
            row.addWidget(test_btn)

            edit_btn = QPushButton("Edit")
            edit_btn.setProperty("comicVariant", "mint")
            edit_btn.clicked.connect(lambda _=False, r=rem: self._open_edit_dialog(r))
            row.addWidget(edit_btn)

            toggle_btn = QPushButton("Resume" if not rem.is_active else "Pause")
            toggle_btn.clicked.connect(lambda _=False, r=rem: self._toggle_active(r))
            row.addWidget(toggle_btn)

            del_btn = QPushButton("Delete")
            del_btn.setProperty("comicVariant", "danger")
            del_btn.clicked.connect(lambda _=False, r=rem: self._delete_reminder(r))
            row.addWidget(del_btn)

            self._list_layout.addWidget(card)

        self._list_layout.addStretch(1)
