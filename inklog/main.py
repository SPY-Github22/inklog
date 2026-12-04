"""CLI entry point and single-instance launcher for InkLog."""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from inklog.app import InkLogMainWindow
from inklog.db import InkLogDB, default_db_path
from inklog.theme import build_app_font, build_stylesheet, pick_comic_font_family
from inklog.widgets import create_app_icon


def _socket_name(db_path: Path) -> str:
    digest = hashlib.sha1(str(db_path.resolve()).encode("utf-8")).hexdigest()[:12]
    return f"inklog-instance-{digest}"


def _signal_existing_instance(server_name: str, command: str) -> bool:
    sock = QLocalSocket()
    sock.connectToServer(server_name)
    if not sock.waitForConnected(250):
        return False
    sock.write(command.encode("utf-8"))
    sock.flush()
    sock.waitForBytesWritten(250)
    sock.disconnectFromServer()
    return True


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="InkLog — Comic-style daily schedule & tracker")
    parser.add_argument(
        "--db",
        type=Path,
        default=None,
        help="Path to SQLite database file (defaults to ~/.local/share/inklog/inklog.db)",
    )
    parser.add_argument(
        "--no-tray",
        action="store_true",
        help="Disable system tray icon and exit cleanly when window closes",
    )
    parser.add_argument(
        "--toggle",
        action="store_true",
        help="If InkLog is already running, toggle its window visibility",
    )
    parser.add_argument(
        "--no-seed",
        action="store_true",
        help="Do not create starter schedule items on a brand-new database",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    db_path = args.db if args.db is not None else default_db_path()
    server_name = _socket_name(db_path)

    app = QApplication(sys.argv if argv is None else ["inklog", *argv])
    app.setApplicationName("InkLog")
    app.setDesktopFileName("inklog")
    app.setWindowIcon(create_app_icon(64))

    command = "toggle" if args.toggle else "show"
    if _signal_existing_instance(server_name, command):
        return 0

    font_family = pick_comic_font_family()
    app.setFont(build_app_font(11))
    app.setStyleSheet(build_stylesheet(font_family))

    db = InkLogDB(db_path)
    if not args.no_seed:
        db.seed_starter_schedule()

    window = InkLogMainWindow(db, enable_tray=not args.no_tray)
    if not args.no_tray:
        app.setQuitOnLastWindowClosed(False)

    # Single-instance IPC listener
    QLocalServer.removeServer(server_name)
    server = QLocalServer(app)
    server.listen(server_name)

    def _on_new_connection() -> None:
        conn = server.nextPendingConnection()
        if conn is None:
            return
        conn.waitForReadyRead(200)
        msg = bytes(conn.readAll()).decode("utf-8", errors="ignore").strip()
        conn.close()
        if msg == "toggle":
            window.toggle_visibility()
        else:
            window.bring_to_front()

    server.newConnection.connect(_on_new_connection)

    window.show()
    exit_code = app.exec()
    window.daily_view.flush_pending()
    server.close()
    db.close()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
