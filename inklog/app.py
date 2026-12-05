"""Main application window, system tray, search, and backup UI for InkLog."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from inklog.db import InkLogDB
from inklog.exporter import export_json_backup, export_markdown_range, import_json_backup
from inklog.notifier import DesktopNotifier, ReminderScheduler
from inklog.theme import ACCENT_YELLOW, CREAM_PAPER, INK, INK_MUTED, PAPER_BG
from inklog.views.config_view import ConfigView
from inklog.views.daily_view import DailyView
from inklog.views.matrix_view import MatrixView
from inklog.views.reminders_view import RemindersView
from inklog.widgets import ComicCard, ComicPill, create_app_icon


class SearchDialog(QDialog):
    """Quick search across daily notes, per-task notes, and quick tasks."""

    def __init__(self, db: InkLogDB, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.selected_date: date | None = None
        self.setWindowTitle("Search InkLog Notes")
        self.resize(540, 400)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        self.query_input = QLineEdit()
        self.query_input.setPlaceholderText("Search notes or tasks (e.g. workout, bug, idea)...")
        self.query_input.textChanged.connect(self._run_search)
        layout.addWidget(self.query_input)

        self.results_list = QListWidget()
        self.results_list.itemDoubleClicked.connect(self._accept_item)
        layout.addWidget(self.results_list, 1)

        btns = QHBoxLayout()
        btns.addStretch(1)
        open_btn = QPushButton("Open Selected Day")
        open_btn.setProperty("comicVariant", "primary")
        open_btn.clicked.connect(self._accept_current)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.reject)
        btns.addWidget(close_btn)
        btns.addWidget(open_btn)
        layout.addLayout(btns)

    def _run_search(self, text: str) -> None:
        self.results_list.clear()
        for hit in self.db.search_notes(text):
            preview = hit["snippet"].replace("\n", " ").strip()[:100]
            label = f"[{hit['log_date']}] ({hit['kind']}) {hit['title']}"
            if preview:
                label += f" — {preview}"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, hit["log_date"])
            self.results_list.addItem(item)

    def _accept_item(self, item: QListWidgetItem) -> None:
        d_str = item.data(Qt.ItemDataRole.UserRole)
        if d_str:
            self.selected_date = date.fromisoformat(str(d_str))
            self.accept()

    def _accept_current(self) -> None:
        cur = self.results_list.currentItem()
        if cur is not None:
            self._accept_item(cur)


class InkLogMainWindow(QMainWindow):
    """Primary desktop window with comic header, 3 views, and system tray support."""

    def __init__(self, db: InkLogDB, *, enable_tray: bool = True) -> None:
        super().__init__()
        self.db = db
        self._force_quit = False
        self._tray: QSystemTrayIcon | None = None

        self.setWindowTitle("InkLog — Daily Schedule & Infinite Tracker")
        self.setWindowIcon(create_app_icon(64))
        self.resize(1120, 740)
        self.setMinimumSize(780, 540)

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Comic Top Header Strip
        header = QWidget()
        header.setStyleSheet(
            f"background-color: {PAPER_BG}; border-bottom: 2.5px solid {INK};"
        )
        hdr_layout = QHBoxLayout(header)
        hdr_layout.setContentsMargins(16, 10, 16, 10)
        hdr_layout.setSpacing(10)

        brand_pill = ComicPill("INKLOG", ACCENT_YELLOW)
        brand_pill.setStyleSheet(
            f"""
            QLabel {{
                background-color: {ACCENT_YELLOW};
                color: {INK};
                border: 2.5px solid {INK};
                border-radius: 10px;
                padding: 4px 12px;
                font-size: 16px;
                font-weight: 900;
                letter-spacing: 1px;
            }}
            """
        )
        hdr_layout.addWidget(brand_pill)

        # Navigation tabs
        self.tab_daily = QPushButton("Daily")
        self.tab_matrix = QPushButton("Infinite Matrix")
        self.tab_reminders = QPushButton("Reminders")
        self.tab_config = QPushButton("Configure Schedule")
        self._nav_buttons = [
            self.tab_daily,
            self.tab_matrix,
            self.tab_reminders,
            self.tab_config,
        ]
        for idx, btn in enumerate(self._nav_buttons):
            btn.setCheckable(True)
            btn.setProperty("comicTab", True)
            btn.clicked.connect(lambda _=False, i=idx: self.switch_tab(i))
            hdr_layout.addWidget(btn)

        hdr_layout.addStretch(1)

        search_btn = QPushButton("Search Notes")
        search_btn.clicked.connect(self.open_search_dialog)
        hdr_layout.addWidget(search_btn)

        backup_btn = QPushButton("Export / Backup")
        backup_menu = QMenu(backup_btn)
        backup_menu.addAction("Export Last 30 Days to Markdown...", self._export_markdown)
        backup_menu.addAction("Save Full JSON Backup...", self._export_json)
        backup_menu.addAction("Restore from JSON Backup...", self._import_json)
        backup_btn.setMenu(backup_menu)
        hdr_layout.addWidget(backup_btn)

        root.addWidget(header)

        # Stacked Views
        self.stack = QStackedWidget()
        self.daily_view = DailyView(self.db)
        self.matrix_view = MatrixView(self.db)
        self.reminders_view = RemindersView(self.db)
        self.config_view = ConfigView(self.db)

        self.stack.addWidget(self.daily_view)
        self.stack.addWidget(self.matrix_view)
        self.stack.addWidget(self.reminders_view)
        self.stack.addWidget(self.config_view)
        root.addWidget(self.stack, 1)

        # Cross-view synchronization
        self.daily_view.add_schedule_requested.connect(
            lambda: self.config_view.open_new_dialog(self.daily_view.current_date)
        )
        self.daily_view.data_changed.connect(self.matrix_view.refresh)
        self.matrix_view.data_changed.connect(self.daily_view.refresh)
        self.matrix_view.open_date_requested.connect(self._open_date_from_matrix)
        self.config_view.schedule_changed.connect(self._on_schedule_changed)

        # Desktop Notification & Reminder Scheduler
        self.notifier = DesktopNotifier(
            tray_provider=lambda: self._tray,
            enable_sound=enable_tray,
            parent=self,
        )
        self.scheduler = ReminderScheduler(self.db, self.notifier, parent=self)
        self.scheduler.data_changed.connect(self._on_reminder_data_changed)
        self.scheduler.open_requested.connect(self.bring_to_front)
        self.reminders_view.test_notify_requested.connect(self.scheduler.test_fire_reminder)
        self.reminders_view.reminders_changed.connect(lambda: self.scheduler.check_now())

        # Shortcuts
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self.open_search_dialog)
        QShortcut(QKeySequence("Ctrl+1"), self, activated=lambda: self.switch_tab(0))
        QShortcut(QKeySequence("Ctrl+2"), self, activated=lambda: self.switch_tab(1))
        QShortcut(QKeySequence("Ctrl+3"), self, activated=lambda: self.switch_tab(2))
        QShortcut(QKeySequence("Ctrl+4"), self, activated=lambda: self.switch_tab(3))
        QShortcut(QKeySequence("Ctrl+Q"), self, activated=self.quit_application)

        self.switch_tab(0)

        self._tray_retries = 0
        if enable_tray:
            self._ensure_tray_ready()
            self.scheduler.start()

    def _ensure_tray_ready(self) -> None:
        if self._tray is not None or self._force_quit:
            return
        if QSystemTrayIcon.isSystemTrayAvailable():
            self._setup_tray()
        elif self._tray_retries < 15:
            self._tray_retries += 1
            QTimer.singleShot(1000, self._ensure_tray_ready)

    def _setup_tray(self) -> None:
        self._tray = QSystemTrayIcon(create_app_icon(64), self)
        self._tray.setToolTip("InkLog — Daily Schedule & Tracker")
        menu = QMenu(self)

        toggle_action = QAction("Show / Hide InkLog", self)
        toggle_action.triggered.connect(self.toggle_visibility)
        menu.addAction(toggle_action)

        today_action = QAction("Jump to Today", self)
        today_action.triggered.connect(self._tray_open_today)
        menu.addAction(today_action)

        rem_action = QAction("New Reminder...", self)
        rem_action.triggered.connect(self._tray_new_reminder)
        menu.addAction(rem_action)

        menu.addSeparator()
        quit_action = QAction("Quit InkLog", self)
        quit_action.triggered.connect(self.quit_application)
        menu.addAction(quit_action)

        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._on_tray_activated)
        self._tray.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.toggle_visibility()

    def toggle_visibility(self) -> None:
        if self.isVisible() and not self.isMinimized():
            self.daily_view.flush_pending()
            self.hide()
        else:
            self.bring_to_front()

    def bring_to_front(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _tray_open_today(self) -> None:
        self.daily_view.set_date(date.today())
        self.switch_tab(0)
        self.bring_to_front()

    def _tray_new_reminder(self) -> None:
        self.switch_tab(2)
        self.bring_to_front()
        self.reminders_view.open_new_dialog()

    def switch_tab(self, index: int) -> None:
        self.daily_view.flush_pending()
        for i, btn in enumerate(self._nav_buttons):
            btn.setChecked(i == index)
        self.stack.setCurrentIndex(index)
        if index == 0:
            self.daily_view.refresh()
        elif index == 1:
            self.matrix_view.refresh()
        elif index == 2:
            self.reminders_view.refresh()
        elif index == 3:
            self.config_view.refresh()

    def _open_date_from_matrix(self, target: date) -> None:
        self.daily_view.set_date(target)
        self.switch_tab(0)

    def _on_schedule_changed(self) -> None:
        self.daily_view.refresh()
        self.matrix_view.refresh()
        self.reminders_view.refresh()

    def _on_reminder_data_changed(self) -> None:
        self.daily_view.refresh()
        self.matrix_view.refresh()
        self.reminders_view.refresh()

    def open_search_dialog(self) -> None:
        self.daily_view.flush_pending()
        dlg = SearchDialog(self.db, self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.selected_date is not None:
            self.daily_view.set_date(dlg.selected_date)
            self.switch_tab(0)

    def _export_markdown(self) -> None:
        self.daily_view.flush_pending()
        today = date.today()
        default_name = str(Path.home() / f"inklog-export-{today.isoformat()}.md")
        path_str, _ = QFileDialog.getSaveFileName(
            self, "Export Markdown", default_name, "Markdown Files (*.md)"
        )
        if not path_str:
            return
        export_markdown_range(self.db, today - timedelta(days=29), today, Path(path_str))
        QMessageBox.information(self, "Exported", f"Markdown saved to:\n{path_str}")

    def _export_json(self) -> None:
        self.daily_view.flush_pending()
        today = date.today()
        default_name = str(Path.home() / f"inklog-backup-{today.isoformat()}.json")
        path_str, _ = QFileDialog.getSaveFileName(
            self, "Save JSON Backup", default_name, "JSON Files (*.json)"
        )
        if not path_str:
            return
        export_json_backup(self.db, Path(path_str))
        QMessageBox.information(self, "Backup Saved", f"JSON backup saved to:\n{path_str}")

    def _import_json(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self, "Restore JSON Backup", str(Path.home()), "JSON Files (*.json)"
        )
        if not path_str:
            return
        try:
            safety = import_json_backup(self.db, Path(path_str))
        except Exception as exc:
            QMessageBox.critical(self, "Restore Failed", f"Could not restore backup:\n{exc}")
            return
        self.daily_view.refresh()
        self.matrix_view.refresh()
        self.config_view.refresh()
        QMessageBox.information(
            self,
            "Restored",
            f"Backup restored cleanly!\nPre-restore safety backup kept at:\n{safety}",
        )

    def quit_application(self) -> None:
        self._force_quit = True
        self.scheduler.stop()
        self.daily_view.flush_pending()
        if self._tray is not None:
            self._tray.hide()
        self.close()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.daily_view.flush_pending()
        if not self._force_quit and self._tray is not None and self._tray.isVisible():
            self.hide()
            event.ignore()
            return
        super().closeEvent(event)
