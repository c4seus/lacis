from types import SimpleNamespace

import pytest
from PySide6.QtGui import QAccessible, QAccessibleAnnouncementEvent
from PySide6.QtWidgets import QWidget
from pytestqt.qtbot import QtBot

from lacis.ui import announcements
from lacis.ui.announcements import ASSERTIVE, POLITE, announce


def test_an_announcement_reaches_the_accessibility_layer(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN
    widget = QWidget()
    qtbot.addWidget(widget)
    events: list[tuple[str, QAccessible.AnnouncementPoliteness]] = []
    update_accessibility = QAccessible.updateAccessibility

    def record(event: QAccessibleAnnouncementEvent) -> None:
        events.append((event.message(), event.politeness()))
        update_accessibility(event)

    monkeypatch.setattr(announcements, "QAccessible", SimpleNamespace(updateAccessibility=record))

    # WHEN
    announce(widget, "Le nom de l'enquête est obligatoire.")
    announce(widget, "3 résultats dans le registre national.", POLITE)

    # THEN
    assert events == [
        ("Le nom de l'enquête est obligatoire.", ASSERTIVE),
        ("3 résultats dans le registre national.", POLITE),
    ]
