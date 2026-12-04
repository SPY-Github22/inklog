"""Unit tests for InkLog Markdown and JSON exporter."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from inklog.db import InkLogDB
from inklog.exporter import export_json_backup, export_markdown_range, import_json_backup


class TestExporter(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db = InkLogDB(self.root / "inklog.db")

    def tearDown(self) -> None:
        self.db.close()
        self.tmp.cleanup()

    def test_markdown_export(self) -> None:
        it = self.db.create_schedule_item("Morning Coffee & Plan", "08:00", start_date="2026-12-04")
        self.db.set_check_state(it.id, "2026-12-04", True)
        self.db.set_task_note(it.id, "2026-12-04", "Oat latte + top 3 goals")
        self.db.create_adhoc_task("2026-12-04", "Call dentist", "15:00")
        self.db.save_daily_note("2026-12-04", "Felt great all morning.", "☀️")

        md_path = self.root / "export.md"
        export_markdown_range(self.db, date(2026, 12, 4), date(2026, 12, 5), md_path)
        text = md_path.read_text(encoding="utf-8")
        self.assertIn("- [x] `08:00` Morning Coffee & Plan", text)
        self.assertIn("Note: Oat latte + top 3 goals", text)
        self.assertIn("- [ ] `15:00` Call dentist *(quick task)*", text)
        self.assertIn("Felt great all morning.", text)

    def test_json_backup_and_restore_creates_safety_backup(self) -> None:
        it = self.db.create_schedule_item("Stretch", "07:00", start_date="2026-12-01")
        self.db.set_check_state(it.id, "2026-12-04", True)
        backup_path = self.root / "backup.json"
        export_json_backup(self.db, backup_path)

        # Modify DB, then restore from backup_path
        self.db.create_schedule_item("Extra Temp Item", start_date="2026-12-04")
        safety_path = import_json_backup(self.db, backup_path)
        self.assertIsNotNone(safety_path)
        assert safety_path is not None
        self.assertTrue(safety_path.exists())
        safety_data = json.loads(safety_path.read_text(encoding="utf-8"))
        self.assertEqual(len(safety_data["schedule_items"]), 2)
        self.assertEqual(len(self.db.list_schedule_items()), 1)


if __name__ == "__main__":
    unittest.main()
