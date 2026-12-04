# InkLog

A crisp, paper-white, comic-style native Linux desktop app (PySide6 / Qt6) for tracking your daily schedule, checking off recurring tasks across an infinite timeline, and jotting down daily or per-task notes.

## Features
- **Daily Schedule View**: Time-ordered recurring schedule items + quick ad-hoc tasks with hand-drawn comic checkboxes, expandable per-task notes, and a daily scratchpad.
- **Infinite Matrix View**: Notion-style infinite date grid to inspect, toggle, and track streaks across any past or future date.
- **Schedule Configurator**: Configure tasks with custom colors, time slots, and recurrence (`daily`, `weekdays`, `weekends`, `custom_days`, `once`) with optional start/end bounds (infinite by default).
- **Quick Access**: System tray icon, single-instance window focus, and `.desktop` launcher integration.
- **Local-First Storage**: Offline SQLite database (`~/.local/share/inklog/inklog.db`) with Markdown and JSON export/backup.

## Running
```bash
python3 -m inklog
```

## Testing
```bash
python3 -m unittest discover -s tests -v
```
