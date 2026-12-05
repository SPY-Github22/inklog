"""Unit tests for the InkLog SQLite data layer."""

from __future__ import annotations

import tempfile
import unittest
from datetime import date, datetime, timedelta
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

    def test_standalone_and_schedule_reminders_due_and_snooze(self) -> None:
        rem = self.db.create_reminder(
            "Take vitamins",
            "09:00",
            remind_date="2026-12-05",
            notes="With breakfast",
            recurrence_type="daily",
        )
        missed_old = self.db.create_reminder(
            "Morning meds",
            "07:00",
            remind_date="2026-12-05",
            recurrence_type="once",
        )
        sched = self.db.create_schedule_item(
            "Standup",
            time_slot="09:15",
            recurrence_type="daily",
            start_date="2026-12-01",
            reminder_enabled=True,
            reminder_offset_min=10,  # due at 09:05
        )

        # At 09:06, rem (09:00) and sched (09:05) are due now; missed_old (07:00) is missed today
        now = datetime(2026, 12, 5, 9, 6, 0)
        due_now, missed_today = self.db.get_due_reminders(now=now, catchup_window_minutes=15)
        self.assertEqual([(d.kind, d.ref_id) for d in due_now], [("reminder", rem.id), ("schedule", sched.id)])
        self.assertEqual([(m.kind, m.ref_id) for m in missed_today], [("reminder", missed_old.id)])

        # Snooze schedule reminder for 10m -> not due at 09:06, due at 09:16
        self.db.snooze_reminder("schedule", sched.id, now + timedelta(minutes=10), log_date=now.date())
        due_after_snooze, _ = self.db.get_due_reminders(now=now, catchup_window_minutes=15)
        self.assertEqual([(d.kind, d.ref_id) for d in due_after_snooze], [("reminder", rem.id)])

        due_later, _ = self.db.get_due_reminders(now=now + timedelta(minutes=11), catchup_window_minutes=15)
        self.assertTrue(any(d.kind == "schedule" and d.ref_id == sched.id for d in due_later))

        # Mark rem fired -> does not re-fire same day; checking sched suppresses its reminder
        self.db.mark_reminder_fired("reminder", rem.id, now.date())
        self.db.set_check_state(sched.id, now.date(), True)
        due_done, _ = self.db.get_due_reminders(now=now + timedelta(minutes=11), catchup_window_minutes=15)
        self.assertEqual(due_done, [])


if __name__ == "__main__":
    unittest.main()
