"""Daily Schedule checklist + Notion-style scratchpad view for InkLog."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from PySide6.QtCore import QDate, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
    QDateEdit,
)

from inklog.db import AdhocTask, DayScheduleEntry, InkLogDB
from inklog.theme import (
    ACCENT_GREEN,
    ACCENT_MINT,
    ACCENT_YELLOW,
    CREAM_PAPER,
    INK,
    INK_MUTED,
    PAPER_BG,
)
from inklog.widgets import ComicCard, ComicCheckBox, ComicPill

MOOD_STAMPS = ["", "☀️", "⚡", "☕", "🔥", "🎯", "😴"]


class TaskRowCard(ComicCard):
    """A single checkable schedule or ad-hoc task card with expandable note."""

    def __init__(
        self,
        *,
        title: str,
        time_slot: str,
        color_badge: str,
        checked: bool,
        task_note: str,
        streak: int = 0,
        is_adhoc: bool = False,
        on_toggle=None,
        on_note_save=None,
        on_delete_adhoc=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent, fill_color=PAPER_BG, shadow_offset=3, radius=11)
        self._on_note_save = on_note_save
        self._color_badge = color_badge

        self._note_timer = QTimer(self)
        self._note_timer.setSingleShot(True)
        self._note_timer.setInterval(350)
        self._note_timer.timeout.connect(self._flush_note)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 9, 12, 9)
        outer.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(10)

        self.checkbox = ComicCheckBox(checked=checked, accent_color=color_badge)
        if on_toggle is not None:
            self.checkbox.toggled_state.connect(on_toggle)
        self.checkbox.toggled_state.connect(self._update_title_style)
        top.addWidget(self.checkbox)

        if time_slot:
            top.addWidget(ComicPill(time_slot, color_badge))

        self.title_label = QLabel(title)
        self.title_label.setWordWrap(True)
        top.addWidget(self.title_label, 1)

        if streak > 0:
            top.addWidget(ComicPill(f"🔥 {streak}d", ACCENT_YELLOW))
        elif is_adhoc:
            top.addWidget(ComicPill("Quick", CREAM_PAPER))

        self.note_btn = QPushButton("Note ✓" if task_note.strip() else "Note")
        self.note_btn.setCheckable(True)
        self.note_btn.setChecked(bool(task_note.strip()))
        self.note_btn.setProperty("comicVariant", "mint" if task_note.strip() else "")
        self.note_btn.setMinimumWidth(68)
        self.note_btn.toggled.connect(self._toggle_note_area)
        top.addWidget(self.note_btn)

        if is_adhoc and on_delete_adhoc is not None:
            del_btn = QPushButton("×")
            del_btn.setFixedWidth(34)
            del_btn.setToolTip("Remove quick task")
            del_btn.setProperty("compactIcon", True)
            del_btn.setProperty("comicVariant", "danger")
            del_btn.clicked.connect(on_delete_adhoc)
            top.addWidget(del_btn)

        outer.addLayout(top)

        self.note_input = QPlainTextEdit(task_note)
        self.note_input.setPlaceholderText("Add a quick note for this task on this day...")
        self.note_input.setFixedHeight(70)
        self.note_input.setVisible(bool(task_note.strip()))
        self.note_input.textChanged.connect(self._on_note_edited)
        outer.addWidget(self.note_input)

        self._update_title_style(checked)

    def _update_title_style(self, checked: bool) -> None:
        if checked:
            self.title_label.setStyleSheet(
                f"font-size: 15px; font-weight: 700; color: {INK_MUTED}; text-decoration: line-through;"
            )
            self.set_fill_color(CREAM_PAPER)
        else:
            self.title_label.setStyleSheet(
                f"font-size: 15px; font-weight: 700; color: {INK};"
            )
            self.set_fill_color(PAPER_BG)

    def _toggle_note_area(self, visible: bool) -> None:
        self.note_input.setVisible(visible)
        if visible:
            self.note_input.setFocus()

    def _on_note_edited(self) -> None:
        has_text = bool(self.note_input.toPlainText().strip())
        self.note_btn.setText("Note ✓" if has_text else "Note")
        self._note_timer.start()

    def _flush_note(self) -> None:
        if self._on_note_save is not None:
            self._on_note_save(self.note_input.toPlainText())

    def flush_pending(self) -> None:
        if self._note_timer.isActive():
            self._note_timer.stop()
            self._flush_note()


class DailyView(QWidget):
    """Primary Notion-like Daily Schedule + Scratchpad workspace."""

    add_schedule_requested = Signal()
    data_changed = Signal()

    def __init__(self, db: InkLogDB, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.current_date: date = date.today()
        self._row_cards: list[TaskRowCard] = []
        self._loading_note = False

        self._daily_note_timer = QTimer(self)
        self._daily_note_timer.setSingleShot(True)
        self._daily_note_timer.setInterval(400)
        self._daily_note_timer.timeout.connect(self._save_daily_note_now)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 16)
        root.setSpacing(12)

        # Top Date Navigation & Progress Bar
        nav_card = ComicCard(fill_color=CREAM_PAPER, shadow_offset=3, radius=12)
        nav = QHBoxLayout(nav_card)
        nav.setContentsMargins(12, 8, 12, 8)
        nav.setSpacing(8)

        prev_btn = QPushButton("← Prev")
        prev_btn.clicked.connect(lambda: self.set_date(self.current_date - timedelta(days=1)))
        nav.addWidget(prev_btn)

        today_btn = QPushButton("Today")
        today_btn.setProperty("comicVariant", "primary")
        today_btn.clicked.connect(lambda: self.set_date(date.today()))
        nav.addWidget(today_btn)

        next_btn = QPushButton("Next →")
        next_btn.clicked.connect(lambda: self.set_date(self.current_date + timedelta(days=1)))
        nav.addWidget(next_btn)

        self.date_picker = QDateEdit()
        self.date_picker.setCalendarPopup(True)
        self.date_picker.setDisplayFormat("yyyy-MM-dd")
        self.date_picker.setMinimumWidth(134)
        self.date_picker.dateChanged.connect(self._on_picker_changed)
        nav.addWidget(self.date_picker)

        self.day_heading = QLabel("")
        self.day_heading.setStyleSheet("font-size: 17px; font-weight: 800; padding-left: 6px;")
        nav.addWidget(self.day_heading, 1)

        self.progress_pill = ComicPill("0 / 0 Done", ACCENT_GREEN)
        nav.addWidget(self.progress_pill)

        new_sched_btn = QPushButton("+ Schedule Item")
        new_sched_btn.setProperty("comicVariant", "mint")
        new_sched_btn.clicked.connect(self.add_schedule_requested.emit)
        nav.addWidget(new_sched_btn)

        root.addWidget(nav_card)

        # Split workspace: Checklist (left) + Daily Scratchpad Notes (right)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(10)

        # Left Pane: Checklist + Quick Ad-hoc Bar
        left_pane = QWidget()
        left_layout = QVBoxLayout(left_pane)
        left_layout.setContentsMargins(0, 0, 4, 0)
        left_layout.setSpacing(10)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self._tasks_host = QWidget()
        self._tasks_layout = QVBoxLayout(self._tasks_host)
        self._tasks_layout.setContentsMargins(2, 2, 8, 8)
        self._tasks_layout.setSpacing(10)
        scroll.setWidget(self._tasks_host)
        left_layout.addWidget(scroll, 1)

        quick_card = ComicCard(fill_color=CREAM_PAPER, shadow_offset=3, radius=11)
        quick_row = QHBoxLayout(quick_card)
        quick_row.setContentsMargins(10, 8, 10, 8)
        quick_row.setSpacing(8)

        self.quick_time_input = QLineEdit()
        self.quick_time_input.setPlaceholderText("Time")
        self.quick_time_input.setFixedWidth(78)
        quick_row.addWidget(self.quick_time_input)

        self.quick_title_input = QLineEdit()
        self.quick_title_input.setPlaceholderText("Add a quick one-off task for this day (press Enter)...")
        self.quick_title_input.returnPressed.connect(self._add_quick_task)
        quick_row.addWidget(self.quick_title_input, 1)

        quick_add_btn = QPushButton("+ Quick Task")
        quick_add_btn.setProperty("comicVariant", "primary")
        quick_add_btn.clicked.connect(self._add_quick_task)
        quick_row.addWidget(quick_add_btn)

        left_layout.addWidget(quick_card)
        splitter.addWidget(left_pane)

        # Right Pane: Daily Notes Scratchpad
        right_card = ComicCard(fill_color=PAPER_BG, shadow_offset=4, radius=12)
        right_layout = QVBoxLayout(right_card)
        right_layout.setContentsMargins(14, 12, 14, 14)
        right_layout.setSpacing(10)

        note_hdr = QHBoxLayout()
        note_title = QLabel("Daily Notes & Log")
        note_title.setStyleSheet("font-size: 17px; font-weight: 800;")
        note_hdr.addWidget(note_title)
        note_hdr.addStretch(1)

        self.save_status_lbl = ComicPill("Saved ✓", CREAM_PAPER)
        note_hdr.addWidget(self.save_status_lbl)
        right_layout.addLayout(note_hdr)

        # Mood stamp strip
        mood_row = QHBoxLayout()
        mood_row.setSpacing(6)
        mood_lbl = QLabel("Vibe:")
        mood_lbl.setStyleSheet(f"color: {INK_MUTED}; font-weight: 700; font-size: 12px;")
        mood_row.addWidget(mood_lbl)
        self._mood_buttons: list[tuple[str, QPushButton]] = []
        for stamp in MOOD_STAMPS:
            btn = QPushButton(stamp if stamp else "None")
            btn.setCheckable(True)
            btn.setProperty("comicTab", True)
            btn.setProperty("compactIcon", True)
            btn.setMinimumWidth(38 if stamp else 62)
            btn.clicked.connect(lambda _=False, s=stamp: self._select_mood(s))
            mood_row.addWidget(btn)
            self._mood_buttons.append((stamp, btn))
        mood_row.addStretch(1)
        right_layout.addLayout(mood_row)

        self.daily_note_edit = QPlainTextEdit()
        self.daily_note_edit.setPlaceholderText(
            "Write what you actually got done today, reflections, links, or quick reminders...\n\nEverything auto-saves locally."
        )
        self.daily_note_edit.textChanged.connect(self._on_daily_note_changed)
        right_layout.addWidget(self.daily_note_edit, 1)

        splitter.addWidget(right_card)
        splitter.setSizes([600, 400])
        root.addWidget(splitter, 1)

        self.set_date(date.today())

    def flush_pending(self) -> None:
        """Persist any unsaved debounced edits immediately."""
        for card in self._row_cards:
            card.flush_pending()
        if self._daily_note_timer.isActive():
            self._daily_note_timer.stop()
            self._save_daily_note_now()

    def set_date(self, target: date) -> None:
        self.flush_pending()
        self.current_date = target
        self.date_picker.blockSignals(True)
        self.date_picker.setDate(QDate(target.year, target.month, target.day))
        self.date_picker.blockSignals(False)
        self.refresh()

    def _on_picker_changed(self, qdate: QDate) -> None:
        picked = date(qdate.year(), qdate.month(), qdate.day())
        if picked != self.current_date:
            self.set_date(picked)

    def _add_quick_task(self) -> None:
        title = self.quick_title_input.text().strip()
        if not title:
            return
        slot = self.quick_time_input.text().strip()
        self.db.create_adhoc_task(self.current_date, title, slot)
        self.quick_title_input.clear()
        self.quick_time_input.clear()
        self.refresh()
        self.data_changed.emit()

    def _on_toggle_recurring(self, item_id: int, checked: bool) -> None:
        self.db.set_check_state(item_id, self.current_date, checked)
        self._update_progress_only()
        self.data_changed.emit()

    def _on_toggle_adhoc(self, task_id: int, checked: bool) -> None:
        self.db.toggle_adhoc_task(task_id, checked)
        self._update_progress_only()
        self.data_changed.emit()

    def _on_save_recurring_note(self, item_id: int, note: str) -> None:
        self.db.set_task_note(item_id, self.current_date, note)
        self.data_changed.emit()

    def _on_save_adhoc_note(self, task_id: int, note: str) -> None:
        self.db.set_adhoc_note(task_id, note)
        self.data_changed.emit()

    def _on_delete_adhoc(self, task_id: int) -> None:
        self.db.delete_adhoc_task(task_id)
        self.refresh()
        self.data_changed.emit()

    def _on_daily_note_changed(self) -> None:
        if self._loading_note:
            return
        self.save_status_lbl.setText("Saving...")
        self.save_status_lbl.set_badge_color(ACCENT_YELLOW)
        self._daily_note_timer.start()

    def _save_daily_note_now(self) -> None:
        self.db.save_daily_note(
            self.current_date,
            self.daily_note_edit.toPlainText(),
        )
        self.save_status_lbl.setText("Saved ✓")
        self.save_status_lbl.set_badge_color(ACCENT_GREEN)
        self.data_changed.emit()

    def _select_mood(self, stamp: str) -> None:
        for s, btn in self._mood_buttons:
            btn.setChecked(s == stamp)
        self.db.save_daily_note(
            self.current_date,
            self.daily_note_edit.toPlainText(),
            mood_tag=stamp,
        )
        self.save_status_lbl.setText("Saved ✓")
        self.save_status_lbl.set_badge_color(ACCENT_GREEN)
        self.data_changed.emit()

    def _update_progress_only(self) -> None:
        total = len(self._row_cards)
        done = sum(1 for c in self._row_cards if c.checkbox.isChecked())
        if total == 0:
            self.progress_pill.setText("No tasks")
            self.progress_pill.set_badge_color(CREAM_PAPER)
        elif done == total:
            self.progress_pill.setText(f"★ {done}/{total} All Done!")
            self.progress_pill.set_badge_color(ACCENT_GREEN)
        else:
            self.progress_pill.setText(f"{done}/{total} Done")
            self.progress_pill.set_badge_color(ACCENT_YELLOW)

    def refresh(self) -> None:
        """Reload checklist and daily note for current_date."""
        today = date.today()
        if self.current_date == today:
            rel = "Today • "
        elif self.current_date == today - timedelta(days=1):
            rel = "Yesterday • "
        elif self.current_date == today + timedelta(days=1):
            rel = "Tomorrow • "
        else:
            rel = ""
        self.day_heading.setText(f"{rel}{self.current_date.strftime('%A, %b %d, %Y')}")

        self._row_cards.clear()
        while self._tasks_layout.count():
            child = self._tasks_layout.takeAt(0)
            w = child.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        entries, adhoc, note = self.db.get_day_schedule(self.current_date)

        # Combine into chronological display (time-slotted items first, then untimed)
        combined: list[tuple[bool, str, int, DayScheduleEntry | AdhocTask]] = []
        for e in entries:
            combined.append((e.item.time_slot == "", e.item.time_slot, e.item.sort_order, e))
        for a in adhoc:
            combined.append((a.time_slot == "", a.time_slot, 10000 + a.sort_order, a))
        combined.sort(key=lambda tup: (tup[0], tup[1], tup[2]))

        if not combined:
            empty_card = ComicCard(fill_color=CREAM_PAPER, shadow_offset=3, radius=12)
            el = QVBoxLayout(empty_card)
            el.setContentsMargins(18, 18, 18, 18)
            lbl = QLabel(
                "Nothing scheduled for this day yet!\n"
                "Click '+ Schedule Item' for recurring habits or add a quick task below."
            )
            lbl.setWordWrap(True)
            lbl.setStyleSheet("font-size: 14px; font-weight: 700;")
            el.addWidget(lbl)
            self._tasks_layout.addWidget(empty_card)
        else:
            for _, _, _, obj in combined:
                if isinstance(obj, DayScheduleEntry):
                    streak = self.db.get_item_streak(obj.item.id, up_to_date=self.current_date)
                    card = TaskRowCard(
                        title=obj.item.title,
                        time_slot=obj.item.time_slot,
                        color_badge=obj.item.color_badge,
                        checked=obj.checked,
                        task_note=obj.task_note,
                        streak=streak,
                        is_adhoc=False,
                        on_toggle=lambda chk, iid=obj.item.id: self._on_toggle_recurring(iid, chk),
                        on_note_save=lambda txt, iid=obj.item.id: self._on_save_recurring_note(iid, txt),
                    )
                else:
                    card = TaskRowCard(
                        title=obj.title,
                        time_slot=obj.time_slot,
                        color_badge=obj.color_badge,
                        checked=obj.checked,
                        task_note=obj.task_note,
                        streak=0,
                        is_adhoc=True,
                        on_toggle=lambda chk, tid=obj.id: self._on_toggle_adhoc(tid, chk),
                        on_note_save=lambda txt, tid=obj.id: self._on_save_adhoc_note(tid, txt),
                        on_delete_adhoc=lambda _=False, tid=obj.id: self._on_delete_adhoc(tid),
                    )
                self._row_cards.append(card)
                self._tasks_layout.addWidget(card)

        self._tasks_layout.addStretch(1)
        self._update_progress_only()

        self._loading_note = True
        try:
            self.daily_note_edit.setPlainText(note.content)
            for stamp, btn in self._mood_buttons:
                btn.setChecked(stamp == note.mood_tag)
            self.save_status_lbl.setText("Saved ✓")
            self.save_status_lbl.set_badge_color(CREAM_PAPER)
        finally:
            self._loading_note = False
