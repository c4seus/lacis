import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QVBoxLayout, QWidget
from pytestqt.qtbot import QtBot

from accessibility_checks import interactive_widgets_without_accessible_name, tab_order
from lacis.design.icons import IconFactory
from lacis.ui import announcements
from lacis.ui.notifications import (
    KIND_ICON_SIZE,
    MAXIMUM_NOTIFICATIONS,
    MAXIMUM_WIDTH,
    WINDOW_MARGIN,
    NotificationArea,
    NotificationKind,
)

SHORT_DURATION_MILLISECONDS = 50
ADDED = "ACME PLOMBERIE a été ajoutée à l'enquête."
FAILED = "Le service Recherche d'entreprises est indisponible. Réessayez plus tard."

Announcement = tuple[QWidget, str, QAccessible.AnnouncementPoliteness]


@pytest.fixture
def heard(monkeypatch: pytest.MonkeyPatch) -> list[Announcement]:
    messages: list[Announcement] = []

    def record(
        widget: QWidget,
        message: str,
        politeness: QAccessible.AnnouncementPoliteness = announcements.ASSERTIVE,
    ) -> None:
        messages.append((widget, message, politeness))

    monkeypatch.setattr(announcements, "announce", record)

    return messages


class Host(QWidget):
    def __init__(self, icon_factory: IconFactory, duration: int) -> None:
        super().__init__()
        self.field = QLineEdit(self)
        self.field.setAccessibleName("Champ de saisie")
        QVBoxLayout(self).addWidget(self.field, 0, Qt.AlignmentFlag.AlignTop)
        self.area = NotificationArea(self, icon_factory, duration)


@pytest.fixture
def host(qtbot: QtBot, icon_factory: IconFactory) -> Host:
    window = Host(icon_factory, SHORT_DURATION_MILLISECONDS)
    qtbot.addWidget(window)
    window.resize(1000, 700)
    window.show()
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    window.field.setFocus()

    return window


def test_nothing_is_shown_without_notification(host: Host) -> None:
    # WHEN
    area = host.area

    # THEN
    assert not area.isVisible()
    assert area.notifications == []


def test_a_notification_appears_at_the_bottom_centre_of_the_window(host: Host) -> None:
    # WHEN
    notification = host.area.notify(ADDED, NotificationKind.SUCCESS)

    # THEN
    assert notification.isVisible()
    assert notification.message_label.text() == ADDED
    assert notification.property("kind") == "success"
    area = host.area.geometry()
    assert area.width() == MAXIMUM_WIDTH
    assert area.center().x() in {host.width() // 2, host.width() // 2 - 1}
    assert area.bottom() + 1 == host.height() - WINDOW_MARGIN


def test_a_notification_never_takes_the_keyboard_focus(host: Host) -> None:
    # GIVEN
    host.area.notify(ADDED, NotificationKind.SUCCESS)

    # WHEN
    host.area.notify(FAILED, NotificationKind.ERROR)

    # THEN
    assert host.field.hasFocus()
    assert QApplication.focusWidget() is host.field


def test_its_close_button_is_reached_with_tab_and_named(host: Host) -> None:
    # WHEN
    notification = host.area.notify(FAILED, NotificationKind.ERROR)

    # THEN
    assert tab_order(host)[-1] is notification.close_button
    assert notification.close_button.accessibleName() == "Fermer la notification"
    assert interactive_widgets_without_accessible_name(host) == []


def test_a_notification_disappears_after_a_delay(qtbot: QtBot, host: Host) -> None:
    # WHEN
    notification = host.area.notify(ADDED, NotificationKind.SUCCESS)

    # THEN
    assert notification.expiry.isActive()
    qtbot.waitUntil(lambda: host.area.notifications == [], timeout=2000)
    assert not host.area.isVisible()


def test_an_information_disappears_too(qtbot: QtBot, host: Host) -> None:
    # WHEN
    host.area.notify("Expansion terminée\u00a0: 12 entités ajoutées.")

    # THEN
    qtbot.waitUntil(lambda: host.area.notifications == [], timeout=2000)
    assert not host.area.isVisible()


def test_an_error_stays_until_dismissed(qtbot: QtBot, host: Host) -> None:
    # WHEN
    error = host.area.notify(FAILED, NotificationKind.ERROR)

    # THEN
    assert not error.expiry.isActive()
    qtbot.wait(SHORT_DURATION_MILLISECONDS * 4)
    assert host.area.notifications == [error]


def test_an_error_is_dismissed_with_its_close_button(host: Host) -> None:
    # GIVEN
    error = host.area.notify(FAILED, NotificationKind.ERROR)

    # WHEN
    QTest.mouseClick(error.close_button, Qt.MouseButton.LeftButton)

    # THEN
    assert host.area.notifications == []
    assert not host.area.isVisible()


def test_an_error_is_dismissed_with_the_keyboard(host: Host) -> None:
    # GIVEN
    error = host.area.notify(FAILED, NotificationKind.ERROR)
    error.close_button.setFocus()

    # WHEN
    QTest.keyClick(error.close_button, Qt.Key.Key_Space)

    # THEN
    assert host.area.notifications == []


def test_dismissing_twice_does_nothing_more(host: Host) -> None:
    # GIVEN
    error = host.area.notify(FAILED, NotificationKind.ERROR)
    kept = host.area.notify(ADDED, NotificationKind.SUCCESS)
    error.dismiss()

    # WHEN
    host.area.remove(error)

    # THEN
    assert host.area.notifications == [kept]


def test_notifications_pile_up_and_the_oldest_goes_first(host: Host) -> None:
    # WHEN
    shown = [host.area.notify(f"Message {number}") for number in range(MAXIMUM_NOTIFICATIONS + 1)]

    # THEN
    assert host.area.notifications == shown[1:]
    first, second, _ = host.area.notifications
    assert first.y() < second.y()


def test_each_notification_is_announced_and_errors_first(
    host: Host, heard: list[Announcement]
) -> None:
    # GIVEN
    success = host.area.notify(ADDED, NotificationKind.SUCCESS)

    # WHEN
    error = host.area.notify(FAILED, NotificationKind.ERROR)

    # THEN
    assert heard == [
        (success, ADDED, announcements.POLITE),
        (error, FAILED, announcements.ASSERTIVE),
    ]
    assert success.accessibleName() == ADDED


def test_notifications_follow_the_size_of_the_window(host: Host) -> None:
    # GIVEN
    host.area.notify(ADDED, NotificationKind.SUCCESS)

    # WHEN
    host.resize(400, 500)
    host.area.place()

    # THEN
    area = host.area.geometry()
    assert area.width() == 400 - 2 * WINDOW_MARGIN
    assert area.bottom() + 1 == 500 - WINDOW_MARGIN


@pytest.mark.parametrize(
    ("kind", "icon_name", "spoken"),
    [
        (NotificationKind.SUCCESS, "success", "Succès"),
        (NotificationKind.INFORMATION, "information", "Information"),
        (NotificationKind.ERROR, "error", "Erreur"),
    ],
    ids=str,
)
def test_each_kind_of_notification_has_its_own_icon(
    host: Host, icon_factory: IconFactory, kind: NotificationKind, icon_name: str, spoken: str
) -> None:
    # GIVEN
    expected = icon_factory.icon(icon_name).pixmap(KIND_ICON_SIZE, KIND_ICON_SIZE).toImage()

    # WHEN
    notification = host.area.notify(ADDED, kind)

    # THEN
    assert notification.kind_icon.pixmap().toImage() == expected
    assert notification.kind_icon.accessibleName() == spoken
    assert notification.kind_icon.x() < notification.message_label.x()
