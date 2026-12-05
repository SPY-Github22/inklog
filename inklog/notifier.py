"""KDE D-Bus desktop notification engine and reminder scheduler for InkLog."""

from __future__ import annotations

import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QObject, QProcess, QTimer, SLOT, Signal, Slot
from PySide6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage
from PySide6.QtWidgets import QSystemTrayIcon

from inklog.db import DueReminder, InkLogDB


def _find_icon_name_or_path() -> str:
    svg = Path.home() / ".local" / "share" / "icons" / "hicolor" / "scalable" / "apps" / "inklog.svg"
    return str(svg) if svg.exists() else "inklog"


class DesktopNotifier(QObject):
    """Sends native KDE/freedesktop desktop notifications with interactive actions."""

    action_triggered = Signal(str, int, str, str)  # (kind, ref_id, log_date, action_key)

    def __init__(
        self,
        tray_provider: Optional[Callable[[], Optional[QSystemTrayIcon]]] = None,
        *,
        enable_sound: bool = True,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._tray_provider = tray_provider
        self._enable_sound = enable_sound
        self._pending: dict[int, tuple[str, int, str]] = {}
        self._dbus_connected = False
        self._iface: Optional[QDBusInterface] = None
        self._init_dbus()

    def _init_dbus(self) -> None:
        bus = QDBusConnection.sessionBus()
        if not bus.isConnected():
            return
        self._iface = QDBusInterface(
            "org.freedesktop.Notifications",
            "/org/freedesktop/Notifications",
            "org.freedesktop.Notifications",
            bus,
            self,
        )
        if not self._iface.isValid():
            self._iface = None
            return
        bus.connect(
            "org.freedesktop.Notifications",
            "/org/freedesktop/Notifications",
            "org.freedesktop.Notifications",
            "ActionInvoked",
            self,
            SLOT("_on_action_invoked(uint,QString)"),
        )
        bus.connect(
            "org.freedesktop.Notifications",
            "/org/freedesktop/Notifications",
            "org.freedesktop.Notifications",
            "NotificationClosed",
            self,
            SLOT("_on_notification_closed(uint,uint)"),
        )
        self._dbus_connected = True

    @Slot("uint", str)
    def _on_action_invoked(self, notif_id: int, action_key: str) -> None:
        meta = self._pending.pop(int(notif_id), None)
        if meta is not None:
            kind, ref_id, log_date = meta
            self.action_triggered.emit(kind, ref_id, log_date, action_key)

    @Slot("uint", "uint")
    def _on_notification_closed(self, notif_id: int, _reason: int) -> None:
        self._pending.pop(int(notif_id), None)

    def _play_chime(self) -> None:
        if not self._enable_sound:
            return
        if shutil.which("canberra-gtk-play"):
            QProcess.startDetached("canberra-gtk-play", ["-i", "message-new-instant"])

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
        """Dispatch a desktop notification via D-Bus, notify-send, or Tray fallback."""
        if sound_enabled:
            self._play_chime()

        actions: list[str] = (
            ["done", "Mark Done", "snooze_10", "Snooze 10m"]
            if with_task_actions
            else ["open", "Open InkLog"]
        )

        if self._dbus_connected and self._iface is not None:
            msg = QDBusMessage.createMethodCall(
                "org.freedesktop.Notifications",
                "/org/freedesktop/Notifications",
                "org.freedesktop.Notifications",
                "Notify",
            )
            msg.setArguments(
                [
                    "InkLog",
                    0,
                    _find_icon_name_or_path(),
                    title,
                    body,
                    actions,
                    {"desktop-entry": "inklog"},
                    10000,
                ]
            )
            reply = QDBusConnection.sessionBus().call(msg)
            if reply.type() == QDBusMessage.MessageType.ReplyMessage and reply.arguments():
                notif_id = int(reply.arguments()[0])
                self._pending[notif_id] = (kind, ref_id, log_date)
                return True

        # Fallback 1: notify-send
        if shutil.which("notify-send"):
            QProcess.startDetached(
                "notify-send",
                ["-a", "InkLog", "-i", _find_icon_name_or_path(), title, body],
            )
            return True

        # Fallback 2: Qt System Tray popup
        if self._tray_provider is not None:
            tray = self._tray_provider()
            if tray is not None and tray.isVisible():
                tray.showMessage(title, body, QSystemTrayIcon.MessageIcon.Information, 8000)
                return True

        return False


class ReminderScheduler(QObject):
    """Background timer checking InkLogDB for due reminders and handling actions."""

    data_changed = Signal()
    open_requested = Signal()

    def __init__(
        self,
        db: InkLogDB,
        notifier: DesktopNotifier,
        *,
        poll_interval_ms: int = 15000,
        catchup_window_minutes: int = 15,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.notifier = notifier
        self.catchup_window_minutes = catchup_window_minutes
        self._startup_catchup_done = False

        self.notifier.action_triggered.connect(self._handle_notification_action)

        self._timer = QTimer(self)
        self._timer.setInterval(poll_interval_ms)
        self._timer.timeout.connect(self.check_now)

    def start(self) -> None:
        self._timer.start()
        QTimer.singleShot(1500, self.check_now)

    def stop(self) -> None:
        self._timer.stop()

    def check_now(self, now: Optional[datetime] = None) -> tuple[int, int]:
        """Check due and missed reminders; returns (fired_due_count, missed_summary_count)."""
        current = now or datetime.now()
        due_now, missed_today = self.db.get_due_reminders(
            now=current, catchup_window_minutes=self.catchup_window_minutes
        )

        fired_due = 0
        for item in due_now:
            self._fire_item(item)
            fired_due += 1

        missed_count = 0
        if not self._startup_catchup_done:
            self._startup_catchup_done = True
            if missed_today:
                missed_count = len(missed_today)
                preview = ", ".join(m.title for m in missed_today[:3])
                if missed_count > 3:
                    preview += f" (+{missed_count - 3} more)"
                self.notifier.send(
                    kind="summary",
                    ref_id=0,
                    log_date=current.date().isoformat(),
                    title=f"InkLog: {missed_count} missed reminder{'s' if missed_count > 1 else ''} today",
                    body=preview,
                    sound_enabled=False,
                    with_task_actions=False,
                )
                for m in missed_today:
                    self.db.mark_reminder_fired(m.kind, m.ref_id, m.log_date)

        if fired_due > 0 or missed_count > 0:
            self.data_changed.emit()
        return fired_due, missed_count

    def _fire_item(self, item: DueReminder) -> None:
        prefix = "⏰ " if item.kind == "reminder" else "📌 "
        self.notifier.send(
            kind=item.kind,
            ref_id=item.ref_id,
            log_date=item.log_date,
            title=f"{prefix}{item.title}",
            body=item.body,
            sound_enabled=item.sound_enabled,
            with_task_actions=item.can_mark_done,
        )
        self.db.mark_reminder_fired(item.kind, item.ref_id, item.log_date)

    def test_fire_reminder(self, reminder_id: int) -> bool:
        rem = self.db.get_reminder(reminder_id)
        if rem is None:
            return False
        return self.notifier.send(
            kind="reminder",
            ref_id=rem.id,
            log_date=datetime.now().date().isoformat(),
            title=f"⏰ {rem.title} (Test)",
            body=rem.notes or f"Scheduled for {rem.remind_time}",
            sound_enabled=rem.sound_enabled,
            with_task_actions=True,
        )

    @Slot(str, int, str, str)
    def _handle_notification_action(
        self, kind: str, ref_id: int, log_date: str, action_key: str
    ) -> None:
        if action_key == "open":
            self.open_requested.emit()
            return
        if action_key == "done":
            if kind == "schedule":
                self.db.set_check_state(ref_id, log_date, True)
            elif kind == "reminder":
                self.db.mark_reminder_fired("reminder", ref_id, log_date)
            self.data_changed.emit()
        elif action_key == "snooze_10":
            until = datetime.now() + timedelta(minutes=10)
            self.db.snooze_reminder(kind, ref_id, until, log_date=log_date)
            self.data_changed.emit()
