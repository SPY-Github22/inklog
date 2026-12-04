"""Unit tests for the InkLog SQLite data layer."""

from __future__ import annotations

import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from inklog.db import InkLogDB


class TestInkLogDB(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.db"
        self.db = InkLogDB(self.db_path)

    def tearDown(self) -> None:
        self.db.close()
        self.tmp.cleanup()

    def test_seed_starter_schedule_runs_once(self) -> None:
        first = self.db.seed_starter_schedule(today=date(2026, 12, 4))
        second = self.db.seed_starter_schedule(today=date(2026, 12, 4))
        self.assertTrue(first)
        self.assertFalse(second)
        items = self.db.list_schedule_items()
        self.assertEqual(len(items), 4)

    def test_infinite_recurrence_and_bounds(self) -> None:
        item = self.db.create_schedule_item(
            title="Read 20 pages",
            time_slot="21:00",
            recurrence_type="daily",
            start_date="2026-12-01",
            end_date=None,
        )
        self.assertFalse(item.applies_to(date(2026, 11, 30)))
        self.assertTrue(item.applies_to(date(2026, 12, 1)))
        self.assertTrue(item.applies_to(date(2099, 12, 31)))
        self.assertTrue(item.applies_to(date(3500, 1, 1)))

        wk = self.db.create_schedule_item(
            title="Standup",
            recurrence_type="weekdays",
            start_date="2026-12-01",
        )
        # 2026-12-04 is Friday, 2026-12-05 is Saturday
        self.assertTrue(wk.applies_to(date(2026, 12, 4)))
        self.assertFalse(wk.applies_to(date(2026, 12, 5)))
        self.assertFalse(wk.applies_to(date(2026, 12, 6)))
        self.assertTrue(wk.applies_to(date(2026, 12, 7)))

        custom = self.db.create_schedule_item(
            title="Gym",
            recurrence_type="custom_days",
            recurrence_days=[0, 2, 4],  # Mon, Wed, Fri
            start_date="2026-12-01",
        )
        self.assertTrue(custom.applies_to(date(2026, 12, 4)))  # Friday
        self.assertFalse(custom.applies_to(date(2026, 12, 3)))  # Thursday

    def test_check_logs_and_notes_per_day(self) -> None:
        item = self.db.create_schedule_item(
            title="Hydrate",
            time_slot="08:00",
            recurrence_type="daily",
            start_date="2026-12-01",
        )
        self.db.set_check_state(item.id, "2026-12-04", True)
        self.db.set_task_note(item.id, "2026-12-04", "Drank 2L today")
        self.db.set_task_note(item.id, "2026-12-05", "Only 1L so far")

        entries_4, _, _ = self.db.get_day_schedule("2026-12-04")
        entries_5, _, _ = self.db.get_day_schedule("2026-12-05")
        self.assertTrue(entries_4[0].checked)
        self.assertEqual(entries_4[0].task_note, "Drank 2L today")
        self.assertFalse(entries_5[0].checked)
        self.assertEqual(entries_5[0].task_note, "Only 1L so far")

    def test_adhoc_and_daily_notes_and_search(self) -> None:
        task = self.db.create_adhoc_task("2026-12-04", "Buy sketch pens", "17:00")
        self.db.toggle_adhoc_task(task.id, True)
        self.db.set_adhoc_note(task.id, "Black fine liner 0.5mm")
        self.db.save_daily_note("2026-12-04", "Productive Friday! Built InkLog.", "⚡")

        _, adhoc, note = self.db.get_day_schedule("2026-12-04")
        self.assertEqual(len(adhoc), 1)
        self.assertTrue(adhoc[0].checked)
        self.assertEqual(adhoc[0].task_note, "Black fine liner 0.5mm")
        self.assertEqual(note.content, "Productive Friday! Built InkLog.")
        self.assertEqual(note.mood_tag, "⚡")

        hits = self.db.search_notes("InkLog")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["log_date"], "2026-12-04")

    def test_streak_calculation(self) -> None:
        item = self.db.create_schedule_item(
            title="Code Kata",
            recurrence_type="daily",
            start_date="2026-12-01",
        )
        for offset in (0, 1, 2):  # Dec 1, 2, 3 checked; Dec 4 unchecked
            self.db.set_check_state(item.id, date(2026, 12, 1) + timedelta(days=offset), True)
        self.assertEqual(self.db.get_item_streak(item.id, up_to_date="2026-12-04"), 3)
        self.db.set_check_state(item.id, "2026-12-04", True)
        self.assertEqual(self.db.get_item_streak(item.id, up_to_date="2026-12-04"), 4)

    def test_snapshot_roundtrip(self) -> None:
        it = self.db.create_schedule_item("Journal", start_date="2026-12-01")
        self.db.set_check_state(it.id, "2026-12-04", True)
        self.db.save_daily_note("2026-12-04", "Snapshot note", "✨")
        snap = self.db.export_raw_snapshot()

        db2_path = Path(self.tmp.name) / "restored.db"
        with InkLogDB(db2_path) as db2:
            db2.restore_raw_snapshot(snap)
            entries, _, note = db2.get_day_schedule("2026-12-04")
            self.assertEqual(len(entries), 1)
            self.assertTrue(entries[0].checked)
            self.assertEqual(note.content, "Snapshot note")

    def test_validation_guards(self) -> None:
        with self.assertRaises(ValueError):
            self.db.create_schedule_item("   ")
        with self.assertRaises(ValueError):
            self.db.create_schedule_item("Bad range", start_date="2026-12-10", end_date="2026-12-01")


if __name__ == "__main__":
    unittest.main()
