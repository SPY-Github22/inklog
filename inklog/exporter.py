"""Markdown and JSON export/restore helpers for InkLog."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

from inklog.db import InkLogDB


def _atomic_write_text(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.tmp")
    tmp_path.write_text(text, encoding="utf-8")
    tmp_path.replace(path)
    return path


def render_day_markdown(db: InkLogDB, target_date: date) -> str:
    """Render a single day's schedule, ad-hoc tasks, and notes as Markdown."""
    entries, adhoc, note = db.get_day_schedule(target_date)
    lines: list[str] = [f"## {target_date.isoformat()} ({target_date.strftime('%A')})"]
    if note.mood_tag:
        lines.append(f"Mood: {note.mood_tag}")
    lines.append("")

    if entries or adhoc:
        lines.append("### Schedule & Tasks")
        for entry in entries:
            mark = "x" if entry.checked else " "
            slot = f"`{entry.item.time_slot}` " if entry.item.time_slot else ""
            lines.append(f"- [{mark}] {slot}{entry.item.title}")
            if entry.task_note.strip():
                for note_line in entry.task_note.strip().splitlines():
                    lines.append(f"  - Note: {note_line}")
        for task in adhoc:
            mark = "x" if task.checked else " "
            slot = f"`{task.time_slot}` " if task.time_slot else ""
            lines.append(f"- [{mark}] {slot}{task.title} *(quick task)*")
            if task.task_note.strip():
                for note_line in task.task_note.strip().splitlines():
                    lines.append(f"  - Note: {note_line}")
        lines.append("")

    if note.content.strip():
        lines.append("### Daily Notes")
        lines.append(note.content.strip())
        lines.append("")

    return "\n".join(lines)


def export_markdown_range(
    db: InkLogDB,
    start_date: date,
    end_date: date,
    output_path: Path,
) -> Path:
    """Export a range of dates to a single Notion-friendly Markdown file."""
    if end_date < start_date:
        raise ValueError("end_date cannot be earlier than start_date.")

    chunks: list[str] = [
        f"# InkLog Export ({start_date.isoformat()} to {end_date.isoformat()})",
        "",
    ]
    cursor = start_date
    while cursor <= end_date:
        chunks.append(render_day_markdown(db, cursor))
        cursor += timedelta(days=1)

    return _atomic_write_text(output_path, "\n".join(chunks).rstrip() + "\n")


def export_json_backup(db: InkLogDB, output_path: Path) -> Path:
    """Write a complete JSON backup of the database atomically."""
    snapshot = db.export_raw_snapshot()
    return _atomic_write_text(
        output_path, json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n"
    )


def import_json_backup(
    db: InkLogDB,
    input_path: Path,
    safety_backup_path: Optional[Path] = None,
) -> Optional[Path]:
    """
    Restore database from a JSON backup after writing a safety rollback snapshot.

    Returns the path to the pre-restore safety backup if created.
    """
    raw = json.loads(input_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or "schedule_items" not in raw:
        raise ValueError("Invalid InkLog JSON backup file.")

    saved_backup: Optional[Path] = None
    if safety_backup_path is None:
        safety_backup_path = db.db_path.with_suffix(".pre_restore.bak.json")
    saved_backup = export_json_backup(db, safety_backup_path)

    db.restore_raw_snapshot(raw)
    return saved_backup
