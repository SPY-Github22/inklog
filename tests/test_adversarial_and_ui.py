"""Adversarial edge-case, contrast, ergonomics, and UI integration tests for InkLog."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QPushButton

from inklog.app import InkLogMainWindow
from inklog.db import BADGE_COLORS, InkLogDB
from inklog.exporter import export_json_backup, import_json_backup
from inklog.theme import CREAM_PAPER, INK, INK_MUTED, PAPER_BG, build_stylesheet, pick_comic_font_family
from inklog.widgets import ComicCheckBox


def _rel_luminance(hex_color: str) -> float:
    c = QColor(hex_color)
    channels = []
    for v in (c.redF(), c.greenF(), c.blueF()):
        channels.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def _contrast_ratio(fg: str, bg: str) -> float:
    l1 = _rel_luminance(fg)
    l2 = _rel_luminance(bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


class TestAdversarialDB(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db = InkLogDB(self.root / "adv.db")

    def tearDown(self) -> None:
        self.db.close()
        self.tmp.cleanup()

    def test_extreme_date_bounds_and_leap_year(self) -> None:
        item = self.db.create_schedule_item(
            "Eternal Habit",
            recurrence_type="daily",
            start_date="0001-01-01",
            end_date=None,
        )
        self.assertTrue(item.applies_to(date(1, 1, 1)))
        self.assertTrue(item.applies_to(date(2024, 2, 29)))
        self.assertTrue(item.applies_to(date(2028, 2, 29)))
        self.assertTrue(item.applies_to(date(9999, 12, 31)))

        # Streak near date.min must not raise OverflowError
        self.db.set_check_state(item.id, date(1, 1, 1), True)
        self.assertEqual(self.db.get_item_streak(item.id, up_to_date=date(1, 1, 1)), 1)

    def test_sql_injection_delimiters_and_large_unicode_notes(self) -> None:
        evil_title = "'; DROP TABLE schedule_items; -- : \"quotes\" \n\t 🚀✨"
        item = self.db.create_schedule_item(evil_title, time_slot="08:00", start_date="2026-01-01")
        huge_note = ("Line with 'quotes', colons: 00:05, pipes | and emoji 🎉\n") * 500
        self.db.set_task_note(item.id, "2026-12-04", huge_note)
        self.db.save_daily_note("2026-12-04", huge_note, "⚡")

        entries, _, note = self.db.get_day_schedule("2026-12-04")
        self.assertEqual(entries[0].item.title, evil_title.strip())
        self.assertEqual(entries[0].task_note, huge_note)
        self.assertEqual(note.content, huge_note)

    def test_concurrent_connections_wal_safety(self) -> None:
        db2 = InkLogDB(self.root / "adv.db")
        try:
            it = self.db.create_schedule_item("Concurrent Task", start_date="2026-12-01")
            db2.set_check_state(it.id, "2026-12-04", True)
            entries, _, _ = self.db.get_day_schedule("2026-12-04")
            self.assertTrue(entries[0].checked)
        finally:
            db2.close()

    def test_corrupted_json_restore_rejected_safely(self) -> None:
        it = self.db.create_schedule_item("Keep Me", start_date="2026-12-01")
        bad_json = self.root / "bad.json"
        bad_json.write_text("{not valid json", encoding="utf-8")
        with self.assertRaises(json.JSONDecodeError):
            import_json_backup(self.db, bad_json)
        # Original DB untouched
        self.assertIsNotNone(self.db.get_schedule_item(it.id))

        wrong_schema = self.root / "wrong.json"
        wrong_schema.write_text('{"hello": "world"}', encoding="utf-8")
        with self.assertRaises(ValueError):
            import_json_backup(self.db, wrong_schema)
        self.assertIsNotNone(self.db.get_schedule_item(it.id))

        # Valid export/import still works
        good_json = self.root / "good.json"
        export_json_backup(self.db, good_json)
        import_json_backup(self.db, good_json)
        self.assertIsNotNone(self.db.get_schedule_item(it.id))


class TestUIContrastErgonomicsAndWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication(["inklog-test"])
        cls.app.setStyleSheet(build_stylesheet(pick_comic_font_family()))

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = InkLogDB(Path(self.tmp.name) / "ui.db")
        self.db.seed_starter_schedule(today=date.today())
        self.win = InkLogMainWindow(self.db, enable_tray=False)
        self.win.show()
        self.app.processEvents()

    def tearDown(self) -> None:
        self.win.quit_application()
        self.db.close()
        self.tmp.cleanup()

    def test_wcag_aa_contrast_on_all_comic_surfaces(self) -> None:
        for bg in [PAPER_BG, CREAM_PAPER, *BADGE_COLORS]:
            ratio = _contrast_ratio(INK, bg)
            self.assertGreaterEqual(
                ratio,
                4.5,
                f"INK {INK} on {bg} contrast ratio {ratio:.2f} < 4.5 WCAG AA",
            )
        muted_on_white = _contrast_ratio(INK_MUTED, PAPER_BG)
        self.assertGreaterEqual(muted_on_white, 4.5)

    def test_ergonomic_target_sizes_at_least_24px(self) -> None:
        checkboxes = self.win.findChildren(ComicCheckBox)
        self.assertGreaterEqual(len(checkboxes), 4)
        for cb in checkboxes:
            self.assertGreaterEqual(cb.width(), 24)
            self.assertGreaterEqual(cb.height(), 24)

        buttons = [b for b in self.win.findChildren(QPushButton) if b.isVisible()]
        self.assertGreater(len(buttons), 0)
        for btn in buttons:
            self.assertGreaterEqual(btn.height(), 24, f"Button '{btn.text()}' height < 24px")

    def test_end_to_end_daily_matrix_and_config_flows(self) -> None:
        # 1. Check first task in DailyView via simulated mouse click
        first_cb = self.win.daily_view.findChildren(ComicCheckBox)[0]
        self.assertFalse(first_cb.isChecked())
        QTest.mouseClick(first_cb, Qt.MouseButton.LeftButton)
        self.app.processEvents()
        self.assertTrue(first_cb.isChecked())

        # 2. Add a quick task via DailyView input
        self.win.daily_view.quick_title_input.setText("Review PR #42")
        QTest.keyClick(self.win.daily_view.quick_title_input, Qt.Key.Key_Return)
        self.app.processEvents()
        _, adhoc, _ = self.db.get_day_schedule(self.win.daily_view.current_date)
        self.assertEqual(len(adhoc), 1)
        self.assertEqual(adhoc[0].title, "Review PR #42")

        # 3. Write daily note and flush
        self.win.daily_view.daily_note_edit.setPlainText("Shipped InkLog today!")
        self.win.daily_view.flush_pending()
        saved_note = self.db.get_daily_note(self.win.daily_view.current_date)
        self.assertEqual(saved_note.content, "Shipped InkLog today!")

        # 4. Switch to Infinite Matrix tab and verify state synced
        self.win.switch_tab(1)
        self.app.processEvents()
        self.assertEqual(self.win.stack.currentIndex(), 1)
        self.assertGreaterEqual(self.win.matrix_view.table.rowCount(), 21)

        # 5. Switch to Reminders tab and verify reminder renders
        self.db.create_reminder("Evening Walk", "19:30", remind_date=date.today().isoformat())
        self.win.switch_tab(2)
        self.app.processEvents()
        self.assertEqual(self.win.stack.currentIndex(), 2)

        # 6. Switch to Configure Schedule tab
        self.win.switch_tab(3)
        self.app.processEvents()
        self.assertEqual(self.win.stack.currentIndex(), 3)


if __name__ == "__main__":
    unittest.main()
