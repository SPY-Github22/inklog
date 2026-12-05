"""Unit tests for ReminderScheduler and notification action handling."""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from inklog.db import InkLogDB
from inklog.notifier import ReminderScheduler


class FakeNotifier(QObject):
    action_triggered = Signal(str, int, str, str)

    def __init__(self) -> None:
        super().__init__()
        self.sent: list[dict] = []

    def send(
        self,
        *,
        kind: str,
        ref_id: int,
        log_date: str,
        title: str,
        body: str,
        sound_enabled: bool = True,
        with_task_actions: bool = True,
    ) -> bool:
        self.sent.append(
            {
                "kind": kind,
                "ref_id": ref_id,
                "log_date": log_date,
                "title": title,
                "body": body,
                "sound_enabled": sound_enabled,
                "with_task_actions": with_task_actions,
            }
        )
        return True


class TestNotifierScheduler(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication(["inklog-notifier-test"])

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = InkLogDB(Path(self.tmp.name) / "notif.db")
        self.notifier = FakeNotifier()
        self.scheduler = ReminderScheduler(self.db, self.notifier)  # type: ignore[arg-type]

    def tearDown(self) -> None:
        self.scheduler.stop()
        self.db.close()
        self.tmp.cleanup()

    def test_due_and_missed_summary_and_action_callbacks(self) -> None:
        self.db.create_reminder("Old Missed", "07:00", remind_date="2026-12-05")
        self.db.create_reminder("Drink Water", "10:00", remind_date="2026-12-05", recurrence_type="daily")
        sched = self.db.create_schedule_item(
            "Focus Sprint",
            time_slot="10:15",
            start_date="2026-12-01",
            reminder_enabled=True,
            reminder_offset_min=10,  # due 10:05
        )

        now = datetime(2026, 12, 5, 10, 6, 0)
        fired_due, missed_count = self.scheduler.check_now(now=now)
        self.assertEqual(fired_due, 2)
        self.assertEqual(missed_count, 1)
        self.assertEqual(len(self.notifier.sent), 3)

        # Second check at same minute must not re-fire
        fired_again, missed_again = self.scheduler.check_now(now=now)
        self.assertEqual((fired_again, missed_again), (0, 0))

        # Simulate clicking "Mark Done" on schedule notification
        self.notifier.action_triggered.emit("schedule", sched.id, "2026-12-05", "done")
        entries, _, _ = self.db.get_day_schedule("2026-12-05")
        self.assertTrue(entries[0].checked)

        # Simulate clicking "Snooze 10m"
        self.notifier.action_triggered.emit("schedule", sched.id, "2026-12-05", "snooze_10")
        row = self.db._conn.execute(
            "SELECT snoozed_until FROM schedule_reminder_state WHERE item_id = ? AND log_date = ?",
            (sched.id, "2026-12-05"),
        ).fetchone()
        self.assertIsNotNone(row["snoozed_until"])


if __name__ == "__main__":
    unittest.main()
