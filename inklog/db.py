"""Local SQLite persistence layer for InkLog."""

from __future__ import annotations

import json
import os
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable, Optional

VALID_RECURRENCE_TYPES = frozenset({"daily", "weekdays", "weekends", "custom_days", "once"})

BADGE_COLORS = [
    "#FFE156",  # Comic Sun Yellow
    "#72EFDD",  # Sky Mint
    "#FF758F",  # Bubblegum Coral
    "#A8F5B3",  # Sprout Green
    "#D4BBFF",  # Pop Lavender
    "#FFD166",  # Tangerine Pop
]

SCHEMA_VERSION = "1"


def default_db_path() -> Path:
    """Return the default XDG-compliant SQLite database path."""
    xdg_data = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg_data) if xdg_data else Path.home() / ".local" / "share"
    return base / "inklog" / "inklog.db"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _parse_date(value: str | date) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    return date.fromisoformat(str(value))


def _parse_days(raw: str | Iterable[int]) -> list[int]:
    if isinstance(raw, str):
        parsed = json.loads(raw) if raw.strip() else []
    else:
        parsed = list(raw)
    cleaned: list[int] = []
    for d in parsed:
        val = int(d)
        if 0 <= val <= 6 and val not in cleaned:
            cleaned.append(val)
    return sorted(cleaned)


@dataclass(slots=True)
class ScheduleItem:
    """A configurable recurring (or single-date) schedule checklist item."""

    id: int
    title: str
    time_slot: str
    recurrence_type: str
    recurrence_days: list[int]
    start_date: str
    end_date: Optional[str]
    color_badge: str
    sort_order: int
    is_active: bool
    created_at: str

    def applies_to(self, target: date | str) -> bool:
        """Return True if this schedule item appears on target_date."""
        if not self.is_active:
            return False
        d = _parse_date(target)
        start = _parse_date(self.start_date)
        if d < start:
            return False
        if self.end_date:
            end = _parse_date(self.end_date)
            if d > end:
                return False

        rtype = self.recurrence_type
        if rtype == "daily":
            return True
        if rtype == "weekdays":
            return d.weekday() < 5
        if rtype == "weekends":
            return d.weekday() >= 5
        if rtype == "custom_days":
            return d.weekday() in self.recurrence_days
        if rtype == "once":
            return d == start
        return False


@dataclass(slots=True)
class DayScheduleEntry:
    """A schedule item paired with its check state and note for a specific date."""

    item: ScheduleItem
    log_date: str
    checked: bool = False
    task_note: str = ""
    checked_at: Optional[str] = None


@dataclass(slots=True)
class AdhocTask:
    """A one-off task added directly to a specific date."""

    id: int
    log_date: str
    title: str
    time_slot: str
    color_badge: str
    checked: bool
    task_note: str
    sort_order: int
    created_at: str


@dataclass(slots=True)
class DailyNote:
    """A Notion-like scratchpad note for a given day."""

    log_date: str
    content: str = ""
    mood_tag: str = ""
    updated_at: str = field(default_factory=_utc_now_iso)


class InkLogDB:
    """SQLite storage engine for InkLog."""

    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), timeout=5.0)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON;")
        self._conn.execute("PRAGMA journal_mode = WAL;")
        self._conn.execute("PRAGMA busy_timeout = 5000;")
        self._init_schema()

    def close(self) -> None:
        """Close the SQLite connection."""
        if self._conn is not None:
            self._conn.close()
            self._conn = None  # type: ignore[assignment]

    def __enter__(self) -> "InkLogDB":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS schedule_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    time_slot TEXT NOT NULL DEFAULT '',
                    recurrence_type TEXT NOT NULL DEFAULT 'daily',
                    recurrence_days TEXT NOT NULL DEFAULT '[]',
                    start_date TEXT NOT NULL,
                    end_date TEXT,
                    color_badge TEXT NOT NULL DEFAULT '#FFE156',
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS check_logs (
                    item_id INTEGER NOT NULL REFERENCES schedule_items(id) ON DELETE CASCADE,
                    log_date TEXT NOT NULL,
                    checked INTEGER NOT NULL DEFAULT 0,
                    task_note TEXT NOT NULL DEFAULT '',
                    checked_at TEXT,
                    PRIMARY KEY (item_id, log_date)
                );

                CREATE INDEX IF NOT EXISTS idx_check_logs_date
                    ON check_logs (log_date);

                CREATE TABLE IF NOT EXISTS adhoc_tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    log_date TEXT NOT NULL,
                    title TEXT NOT NULL,
                    time_slot TEXT NOT NULL DEFAULT '',
                    color_badge TEXT NOT NULL DEFAULT '#72EFDD',
                    checked INTEGER NOT NULL DEFAULT 0,
                    task_note TEXT NOT NULL DEFAULT '',
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_adhoc_tasks_date
                    ON adhoc_tasks (log_date);

                CREATE TABLE IF NOT EXISTS daily_notes (
                    log_date TEXT PRIMARY KEY,
                    content TEXT NOT NULL DEFAULT '',
                    mood_tag TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                );
                """
            )
            self._conn.execute(
                "INSERT OR IGNORE INTO meta (key, value) VALUES ('schema_version', ?)",
                (SCHEMA_VERSION,),
            )

    def seed_starter_schedule(self, today: Optional[date] = None) -> bool:
        """Populate starter schedule items once on a fresh database."""
        row = self._conn.execute(
            "SELECT value FROM meta WHERE key = 'seeded_defaults'"
        ).fetchone()
        if row is not None:
            return False

        count = self._conn.execute("SELECT COUNT(*) FROM schedule_items").fetchone()[0]
        if count > 0:
            with self._conn:
                self._conn.execute(
                    "INSERT OR REPLACE INTO meta (key, value) VALUES ('seeded_defaults', '1')"
                )
            return False

        start = (today or date.today()).isoformat()
        starters = [
            ("Morning Stretch & Water", "07:30", "daily", [], "#FFE156"),
            ("Deep Work / Focus Block", "09:30", "weekdays", [], "#72EFDD"),
            ("Workout / Walk", "18:00", "daily", [], "#A8F5B3"),
            ("Night Review & Plan Tomorrow", "22:00", "daily", [], "#D4BBFF"),
        ]
        for idx, (title, slot, rtype, days, color) in enumerate(starters):
            self.create_schedule_item(
                title=title,
                time_slot=slot,
                recurrence_type=rtype,
                recurrence_days=days,
                start_date=start,
                end_date=None,
                color_badge=color,
                sort_order=idx,
            )
        with self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES ('seeded_defaults', '1')"
            )
        return True

    @staticmethod
    def _row_to_item(row: sqlite3.Row) -> ScheduleItem:
        return ScheduleItem(
            id=int(row["id"]),
            title=str(row["title"]),
            time_slot=str(row["time_slot"]),
            recurrence_type=str(row["recurrence_type"]),
            recurrence_days=_parse_days(str(row["recurrence_days"])),
            start_date=str(row["start_date"]),
            end_date=str(row["end_date"]) if row["end_date"] is not None else None,
            color_badge=str(row["color_badge"]),
            sort_order=int(row["sort_order"]),
            is_active=bool(row["is_active"]),
            created_at=str(row["created_at"]),
        )

    @staticmethod
    def _validate_schedule_fields(
        title: str,
        recurrence_type: str,
        start_date: str | date,
        end_date: Optional[str | date],
    ) -> tuple[str, str, Optional[str]]:
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("Schedule item title cannot be empty.")
        if recurrence_type not in VALID_RECURRENCE_TYPES:
            raise ValueError(f"Unsupported recurrence_type: {recurrence_type}")
        start_d = _parse_date(start_date)
        end_str: Optional[str] = None
        if end_date is not None and str(end_date).strip() != "":
            end_d = _parse_date(end_date)
            if end_d < start_d:
                raise ValueError("end_date cannot be earlier than start_date.")
            end_str = end_d.isoformat()
        return clean_title, start_d.isoformat(), end_str

    def create_schedule_item(
        self,
        title: str,
        time_slot: str = "",
        recurrence_type: str = "daily",
        recurrence_days: Iterable[int] = (),
        start_date: Optional[str | date] = None,
        end_date: Optional[str | date] = None,
        color_badge: str = "#FFE156",
        sort_order: Optional[int] = None,
    ) -> ScheduleItem:
        """Create and persist a new configurable schedule item."""
        effective_start = start_date if start_date is not None else date.today()
        clean_title, start_str, end_str = self._validate_schedule_fields(
            title, recurrence_type, effective_start, end_date
        )
        days = _parse_days(recurrence_days)
        if sort_order is None:
            row = self._conn.execute(
                "SELECT COALESCE(MAX(sort_order), -1) + 1 FROM schedule_items"
            ).fetchone()
            sort_order = int(row[0])

        now = _utc_now_iso()
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO schedule_items (
                    title, time_slot, recurrence_type, recurrence_days,
                    start_date, end_date, color_badge, sort_order, is_active, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    clean_title,
                    time_slot.strip(),
                    recurrence_type,
                    json.dumps(days),
                    start_str,
                    end_str,
                    color_badge.strip() or "#FFE156",
                    int(sort_order),
                    now,
                ),
            )
            item_id = int(cur.lastrowid)
        item = self.get_schedule_item(item_id)
        assert item is not None
        return item

    def get_schedule_item(self, item_id: int) -> Optional[ScheduleItem]:
        """Fetch a single schedule item by ID."""
        row = self._conn.execute(
            "SELECT * FROM schedule_items WHERE id = ?", (item_id,)
        ).fetchone()
        return self._row_to_item(row) if row is not None else None

    def list_schedule_items(self, include_inactive: bool = False) -> list[ScheduleItem]:
        """List schedule items ordered by sort_order, time_slot, id."""
        sql = "SELECT * FROM schedule_items"
        if not include_inactive:
            sql += " WHERE is_active = 1"
        sql += " ORDER BY sort_order ASC, (time_slot = '') ASC, time_slot ASC, id ASC"
        rows = self._conn.execute(sql).fetchall()
        return [self._row_to_item(r) for r in rows]

    def update_schedule_item(
        self,
        item_id: int,
        *,
        title: Optional[str] = None,
        time_slot: Optional[str] = None,
        recurrence_type: Optional[str] = None,
        recurrence_days: Optional[Iterable[int]] = None,
        start_date: Optional[str | date] = None,
        end_date: Optional[str | date] = "__UNSET__",
        color_badge: Optional[str] = None,
        sort_order: Optional[int] = None,
        is_active: Optional[bool] = None,
    ) -> ScheduleItem:
        """Update fields of an existing schedule item."""
        existing = self.get_schedule_item(item_id)
        if existing is None:
            raise KeyError(f"Schedule item {item_id} not found.")

        new_title = existing.title if title is None else title
        new_rtype = existing.recurrence_type if recurrence_type is None else recurrence_type
        new_start = existing.start_date if start_date is None else start_date
        new_end = existing.end_date if end_date == "__UNSET__" else end_date

        clean_title, start_str, end_str = self._validate_schedule_fields(
            new_title, new_rtype, new_start, new_end
        )
        new_days = (
            existing.recurrence_days
            if recurrence_days is None
            else _parse_days(recurrence_days)
        )
        new_slot = existing.time_slot if time_slot is None else time_slot.strip()
        new_color = existing.color_badge if color_badge is None else (color_badge.strip() or existing.color_badge)
        new_order = existing.sort_order if sort_order is None else int(sort_order)
        new_active = existing.is_active if is_active is None else bool(is_active)

        with self._conn:
            self._conn.execute(
                """
                UPDATE schedule_items
                SET title = ?, time_slot = ?, recurrence_type = ?, recurrence_days = ?,
                    start_date = ?, end_date = ?, color_badge = ?, sort_order = ?, is_active = ?
                WHERE id = ?
                """,
                (
                    clean_title,
                    new_slot,
                    new_rtype,
                    json.dumps(new_days),
                    start_str,
                    end_str,
                    new_color,
                    new_order,
                    1 if new_active else 0,
                    item_id,
                ),
            )
        updated = self.get_schedule_item(item_id)
        assert updated is not None
        return updated

    def delete_schedule_item(self, item_id: int) -> None:
        """Permanently delete a schedule item and its check logs."""
        with self._conn:
            self._conn.execute("DELETE FROM schedule_items WHERE id = ?", (item_id,))

    def reorder_schedule_items(self, ordered_ids: list[int]) -> None:
        """Persist a new sort order for the provided item IDs."""
        with self._conn:
            for idx, item_id in enumerate(ordered_ids):
                self._conn.execute(
                    "UPDATE schedule_items SET sort_order = ? WHERE id = ?",
                    (idx, item_id),
                )

    def set_check_state(
        self, item_id: int, target_date: str | date, checked: bool
    ) -> None:
        """Mark or unmark a recurring schedule item for a specific date."""
        d_str = _parse_date(target_date).isoformat()
        checked_at = _utc_now_iso() if checked else None
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO check_logs (item_id, log_date, checked, task_note, checked_at)
                VALUES (?, ?, ?, '', ?)
                ON CONFLICT(item_id, log_date) DO UPDATE SET
                    checked = excluded.checked,
                    checked_at = excluded.checked_at
                """,
                (item_id, d_str, 1 if checked else 0, checked_at),
            )

    def set_task_note(
        self, item_id: int, target_date: str | date, note: str
    ) -> None:
        """Save an optional per-task note for a specific item on a specific date."""
        d_str = _parse_date(target_date).isoformat()
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO check_logs (item_id, log_date, checked, task_note, checked_at)
                VALUES (?, ?, 0, ?, NULL)
                ON CONFLICT(item_id, log_date) DO UPDATE SET
                    task_note = excluded.task_note
                """,
                (item_id, d_str, note),
            )

    def create_adhoc_task(
        self,
        target_date: str | date,
        title: str,
        time_slot: str = "",
        color_badge: str = "#72EFDD",
    ) -> AdhocTask:
        """Create a one-off task on a specific date."""
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("Task title cannot be empty.")
        d_str = _parse_date(target_date).isoformat()
        row = self._conn.execute(
            "SELECT COALESCE(MAX(sort_order), -1) + 1 FROM adhoc_tasks WHERE log_date = ?",
            (d_str,),
        ).fetchone()
        order = int(row[0])
        now = _utc_now_iso()
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO adhoc_tasks (
                    log_date, title, time_slot, color_badge, checked, task_note, sort_order, created_at
                )
                VALUES (?, ?, ?, ?, 0, '', ?, ?)
                """,
                (d_str, clean_title, time_slot.strip(), color_badge.strip() or "#72EFDD", order, now),
            )
            task_id = int(cur.lastrowid)
        fetched = self._conn.execute(
            "SELECT * FROM adhoc_tasks WHERE id = ?", (task_id,)
        ).fetchone()
        assert fetched is not None
        return self._row_to_adhoc(fetched)

    @staticmethod
    def _row_to_adhoc(row: sqlite3.Row) -> AdhocTask:
        return AdhocTask(
            id=int(row["id"]),
            log_date=str(row["log_date"]),
            title=str(row["title"]),
            time_slot=str(row["time_slot"]),
            color_badge=str(row["color_badge"]),
            checked=bool(row["checked"]),
            task_note=str(row["task_note"]),
            sort_order=int(row["sort_order"]),
            created_at=str(row["created_at"]),
        )

    def toggle_adhoc_task(self, task_id: int, checked: bool) -> None:
        """Toggle completion of an ad-hoc task."""
        with self._conn:
            self._conn.execute(
                "UPDATE adhoc_tasks SET checked = ? WHERE id = ?",
                (1 if checked else 0, task_id),
            )

    def set_adhoc_note(self, task_id: int, note: str) -> None:
        """Save note for an ad-hoc task."""
        with self._conn:
            self._conn.execute(
                "UPDATE adhoc_tasks SET task_note = ? WHERE id = ?",
                (note, task_id),
            )

    def delete_adhoc_task(self, task_id: int) -> None:
        """Delete an ad-hoc task."""
        with self._conn:
            self._conn.execute("DELETE FROM adhoc_tasks WHERE id = ?", (task_id,))

    def get_daily_note(self, target_date: str | date) -> DailyNote:
        """Fetch the daily note for target_date (returns empty DailyNote if none)."""
        d_str = _parse_date(target_date).isoformat()
        row = self._conn.execute(
            "SELECT * FROM daily_notes WHERE log_date = ?", (d_str,)
        ).fetchone()
        if row is None:
            return DailyNote(log_date=d_str, content="", mood_tag="", updated_at="")
        return DailyNote(
            log_date=str(row["log_date"]),
            content=str(row["content"]),
            mood_tag=str(row["mood_tag"]),
            updated_at=str(row["updated_at"]),
        )

    def save_daily_note(
        self,
        target_date: str | date,
        content: str,
        mood_tag: Optional[str] = None,
    ) -> DailyNote:
        """Insert or update the daily note for target_date."""
        d_str = _parse_date(target_date).isoformat()
        now = _utc_now_iso()
        existing = self.get_daily_note(d_str)
        effective_mood = existing.mood_tag if mood_tag is None else mood_tag
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO daily_notes (log_date, content, mood_tag, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(log_date) DO UPDATE SET
                    content = excluded.content,
                    mood_tag = excluded.mood_tag,
                    updated_at = excluded.updated_at
                """,
                (d_str, content, effective_mood, now),
            )
        return DailyNote(log_date=d_str, content=content, mood_tag=effective_mood, updated_at=now)

    def get_day_schedule(
        self, target_date: str | date
    ) -> tuple[list[DayScheduleEntry], list[AdhocTask], DailyNote]:
        """Return recurring entries, ad-hoc tasks, and daily note for target_date."""
        d = _parse_date(target_date)
        d_str = d.isoformat()
        items = [it for it in self.list_schedule_items(include_inactive=False) if it.applies_to(d)]

        log_rows = self._conn.execute(
            "SELECT * FROM check_logs WHERE log_date = ?", (d_str,)
        ).fetchall()
        logs_by_item = {int(r["item_id"]): r for r in log_rows}

        entries: list[DayScheduleEntry] = []
        for it in items:
            log = logs_by_item.get(it.id)
            entries.append(
                DayScheduleEntry(
                    item=it,
                    log_date=d_str,
                    checked=bool(log["checked"]) if log else False,
                    task_note=str(log["task_note"]) if log else "",
                    checked_at=str(log["checked_at"]) if log and log["checked_at"] else None,
                )
            )
        entries.sort(key=lambda e: (e.item.time_slot == "", e.item.time_slot, e.item.sort_order, e.item.id))

        adhoc_rows = self._conn.execute(
            """
            SELECT * FROM adhoc_tasks
            WHERE log_date = ?
            ORDER BY (time_slot = '') ASC, time_slot ASC, sort_order ASC, id ASC
            """,
            (d_str,),
        ).fetchall()
        adhoc = [self._row_to_adhoc(r) for r in adhoc_rows]
        note = self.get_daily_note(d_str)
        return entries, adhoc, note

    def get_matrix_slice(
        self,
        start_date: str | date,
        num_days: int,
        include_inactive: bool = False,
    ) -> tuple[list[date], list[ScheduleItem], dict[tuple[int, str], tuple[bool, bool]], set[str]]:
        """
        Load a window of dates for the infinite matrix view.

        Returns (dates, items, cell_map, noted_dates) where:
        - cell_map[(item_id, date_str)] = (checked, has_task_note)
        - noted_dates contains date_str values that have a non-empty daily note.
        """
        if num_days <= 0:
            return [], [], {}, set()
        start = _parse_date(start_date)
        dates = [start + timedelta(days=i) for i in range(num_days)]
        end = dates[-1]
        items = self.list_schedule_items(include_inactive=include_inactive)

        rows = self._conn.execute(
            """
            SELECT item_id, log_date, checked, task_note
            FROM check_logs
            WHERE log_date >= ? AND log_date <= ?
            """,
            (start.isoformat(), end.isoformat()),
        ).fetchall()
        cell_map: dict[tuple[int, str], tuple[bool, bool]] = {}
        for r in rows:
            cell_map[(int(r["item_id"]), str(r["log_date"]))] = (
                bool(r["checked"]),
                bool(str(r["task_note"]).strip()),
            )

        note_rows = self._conn.execute(
            """
            SELECT log_date FROM daily_notes
            WHERE log_date >= ? AND log_date <= ? AND TRIM(content) != ''
            """,
            (start.isoformat(), end.isoformat()),
        ).fetchall()
        noted_dates = {str(r["log_date"]) for r in note_rows}
        return dates, items, cell_map, noted_dates

    def get_item_streak(
        self,
        item_id: int,
        up_to_date: Optional[str | date] = None,
        max_lookback_days: int = 3650,
    ) -> int:
        """Compute current streak of consecutive scheduled days completed up to up_to_date."""
        item = self.get_schedule_item(item_id)
        if item is None or not item.is_active:
            return 0
        ref = _parse_date(up_to_date) if up_to_date is not None else date.today()
        start = _parse_date(item.start_date)
        if ref < start:
            return 0

        rows = self._conn.execute(
            """
            SELECT log_date FROM check_logs
            WHERE item_id = ? AND checked = 1 AND log_date <= ?
            """,
            (item_id, ref.isoformat()),
        ).fetchall()
        checked_dates = {str(r["log_date"]) for r in rows}

        streak = 0
        cursor = ref
        days_checked = 0

        # If today is scheduled and not checked yet, allow streak from yesterday backward
        if item.applies_to(cursor) and cursor.isoformat() not in checked_dates:
            cursor -= timedelta(days=1)

        while cursor >= start and days_checked < max_lookback_days:
            days_checked += 1
            if item.applies_to(cursor):
                if cursor.isoformat() in checked_dates:
                    streak += 1
                else:
                    break
            if cursor == date.min:
                break
            cursor -= timedelta(days=1)
        return streak

    def search_notes(self, query: str, limit: int = 50) -> list[dict[str, str]]:
        """Search daily notes and per-task notes for a text query."""
        q = query.strip()
        if not q:
            return []
        like = f"%{q}%"
        results: list[dict[str, str]] = []

        for r in self._conn.execute(
            """
            SELECT log_date, content FROM daily_notes
            WHERE content LIKE ? ORDER BY log_date DESC LIMIT ?
            """,
            (like, limit),
        ).fetchall():
            results.append(
                {
                    "kind": "Daily Note",
                    "log_date": str(r["log_date"]),
                    "title": "Daily Scratchpad",
                    "snippet": str(r["content"]),
                }
            )

        for r in self._conn.execute(
            """
            SELECT c.log_date, s.title, c.task_note
            FROM check_logs c
            JOIN schedule_items s ON s.id = c.item_id
            WHERE c.task_note LIKE ? ORDER BY c.log_date DESC LIMIT ?
            """,
            (like, limit),
        ).fetchall():
            results.append(
                {
                    "kind": "Task Note",
                    "log_date": str(r["log_date"]),
                    "title": str(r["title"]),
                    "snippet": str(r["task_note"]),
                }
            )

        for r in self._conn.execute(
            """
            SELECT log_date, title, task_note FROM adhoc_tasks
            WHERE title LIKE ? OR task_note LIKE ?
            ORDER BY log_date DESC LIMIT ?
            """,
            (like, like, limit),
        ).fetchall():
            results.append(
                {
                    "kind": "Quick Task",
                    "log_date": str(r["log_date"]),
                    "title": str(r["title"]),
                    "snippet": str(r["task_note"]),
                }
            )

        results.sort(key=lambda x: x["log_date"], reverse=True)
        return results[:limit]

    def export_raw_snapshot(self) -> dict:
        """Return full database snapshot as a JSON-serializable dictionary."""
        items = [
            {
                "id": it.id,
                "title": it.title,
                "time_slot": it.time_slot,
                "recurrence_type": it.recurrence_type,
                "recurrence_days": it.recurrence_days,
                "start_date": it.start_date,
                "end_date": it.end_date,
                "color_badge": it.color_badge,
                "sort_order": it.sort_order,
                "is_active": it.is_active,
                "created_at": it.created_at,
            }
            for it in self.list_schedule_items(include_inactive=True)
        ]
        check_logs = [
            dict(r)
            for r in self._conn.execute(
                "SELECT item_id, log_date, checked, task_note, checked_at FROM check_logs ORDER BY log_date, item_id"
            ).fetchall()
        ]
        adhoc = [
            dict(r)
            for r in self._conn.execute(
                "SELECT id, log_date, title, time_slot, color_badge, checked, task_note, sort_order, created_at FROM adhoc_tasks ORDER BY log_date, sort_order, id"
            ).fetchall()
        ]
        notes = [
            dict(r)
            for r in self._conn.execute(
                "SELECT log_date, content, mood_tag, updated_at FROM daily_notes ORDER BY log_date"
            ).fetchall()
        ]
        return {
            "schema_version": SCHEMA_VERSION,
            "exported_at": _utc_now_iso(),
            "schedule_items": items,
            "check_logs": check_logs,
            "adhoc_tasks": adhoc,
            "daily_notes": notes,
        }

    def restore_raw_snapshot(self, payload: dict) -> None:
        """Replace database contents from a previously exported JSON snapshot."""
        if not isinstance(payload, dict) or "schedule_items" not in payload:
            raise ValueError("Invalid InkLog backup payload.")
        with self._conn:
            self._conn.execute("DELETE FROM check_logs")
            self._conn.execute("DELETE FROM adhoc_tasks")
            self._conn.execute("DELETE FROM daily_notes")
            self._conn.execute("DELETE FROM schedule_items")

            for it in payload.get("schedule_items", []):
                self._conn.execute(
                    """
                    INSERT INTO schedule_items (
                        id, title, time_slot, recurrence_type, recurrence_days,
                        start_date, end_date, color_badge, sort_order, is_active, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        int(it["id"]),
                        str(it["title"]),
                        str(it.get("time_slot", "")),
                        str(it.get("recurrence_type", "daily")),
                        json.dumps(_parse_days(it.get("recurrence_days", []))),
                        str(it["start_date"]),
                        it.get("end_date"),
                        str(it.get("color_badge", "#FFE156")),
                        int(it.get("sort_order", 0)),
                        1 if it.get("is_active", True) else 0,
                        str(it.get("created_at", _utc_now_iso())),
                    ),
                )

            for c in payload.get("check_logs", []):
                self._conn.execute(
                    """
                    INSERT INTO check_logs (item_id, log_date, checked, task_note, checked_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        int(c["item_id"]),
                        str(c["log_date"]),
                        1 if c.get("checked") else 0,
                        str(c.get("task_note", "")),
                        c.get("checked_at"),
                    ),
                )

            for a in payload.get("adhoc_tasks", []):
                self._conn.execute(
                    """
                    INSERT INTO adhoc_tasks (
                        id, log_date, title, time_slot, color_badge, checked, task_note, sort_order, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        int(a["id"]),
                        str(a["log_date"]),
                        str(a["title"]),
                        str(a.get("time_slot", "")),
                        str(a.get("color_badge", "#72EFDD")),
                        1 if a.get("checked") else 0,
                        str(a.get("task_note", "")),
                        int(a.get("sort_order", 0)),
                        str(a.get("created_at", _utc_now_iso())),
                    ),
                )

            for n in payload.get("daily_notes", []):
                self._conn.execute(
                    """
                    INSERT INTO daily_notes (log_date, content, mood_tag, updated_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        str(n["log_date"]),
                        str(n.get("content", "")),
                        str(n.get("mood_tag", "")),
                        str(n.get("updated_at", _utc_now_iso())),
                    ),
                )

            self._conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES ('seeded_defaults', '1')"
            )
