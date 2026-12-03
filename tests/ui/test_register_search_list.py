from collections.abc import Iterator

import httpx
import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtGui import QAccessible
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget
from pytestqt.qtbot import QtBot

from accessibility_checks import interactive_widgets_without_accessible_name
from fake_time import FakeTime
from lacis.collectors.environment import CollectionEnvironment
from lacis.collectors.fake_api import FakeApi
from lacis.collectors.fake_plumbers import FAKE_PLUMBERS_SCENARIO
from lacis.collectors.http_client import CollectorTiming
from lacis.collectors.rate_limiting import RateLimiters
from lacis.design.theme_controller import ThemeController
from lacis.storage.graph_store import GraphStore
from lacis.storage.investigations import InvestigationLibrary
from lacis.ui import announcements
from lacis.ui.main_window import MainWindow
from lacis.ui.notifications import NotificationKind
from lacis.ui.register_search_list import (
    NAVIGATION_HINT,
    SEARCHING_TEXT,
    added_message,
    position_message,
)
from main_windows import open_main_window
from sample_investigation import INVESTIGATION_NAME

WAIT_MILLISECONDS = 10_000

Announcement = tuple[str, QAccessible.AnnouncementPoliteness]


def fake_timing() -> CollectorTiming:
    fake_time = FakeTime()

    return CollectorTiming(
        rate_limiters=RateLimiters(clock=fake_time.clock, sleep=fake_time.sleep),
        sleep=fake_time.sleep,
        monotonic=fake_time.clock,
    )


def environment_answering(handler: httpx.MockTransport) -> CollectionEnvironment:
    return CollectionEnvironment(handler, demo=True, timing=fake_timing())


@pytest.fixture
def heard(monkeypatch: pytest.MonkeyPatch) -> list[Announcement]:
    messages: list[Announcement] = []

    def record(
        widget: QWidget,
        message: str,
        politeness: QAccessible.AnnouncementPoliteness = announcements.ASSERTIVE,
    ) -> None:
        messages.append((message, politeness))

    monkeypatch.setattr(announcements, "announce", record)

    return messages


@pytest.fixture
def main_window(
    qtbot: QtBot,
    settings: QSettings,
    theme_controller: ThemeController,
    library: InvestigationLibrary,
) -> Iterator[MainWindow]:
    environment = environment_answering(httpx.MockTransport(FakeApi(FAKE_PLUMBERS_SCENARIO)))
    main_window = open_main_window(qtbot, settings, theme_controller, library, environment)
    main_window.open_investigation(INVESTIGATION_NAME)
    main_window.header_bar.search_field.setFocus()
    yield main_window
    main_window.register_search.stop()


def search_for(qtbot: QtBot, main_window: MainWindow, text: str) -> None:
    field = main_window.header_bar.search_field
    field.selectAll()
    QTest.keyClicks(field, text)
    QTest.keyClick(field, Qt.Key.Key_Return)
    wait_for_results(qtbot, main_window)


def wait_for_results(qtbot: QtBot, main_window: MainWindow) -> None:
    qtbot.waitUntil(
        lambda: main_window.register_search.search_job is None, timeout=WAIT_MILLISECONDS
    )


def titles(main_window: MainWindow) -> list[str]:
    return [row.title_label.text() for row in main_window.search_popup.rows]


def entity_identifiers(library: InvestigationLibrary) -> set[str]:
    with library.open(INVESTIGATION_NAME) as opened:
        return {entity.identifier for entity in GraphStore(opened.connection).entities()}


def press(main_window: MainWindow, key: Qt.Key) -> None:
    QTest.keyClick(main_window.header_bar.search_field, key)


def test_the_search_is_disabled_before_an_investigation_is_open(
    qtbot: QtBot,
    settings: QSettings,
    theme_controller: ThemeController,
    library: InvestigationLibrary,
) -> None:
    # GIVEN
    environment = environment_answering(httpx.MockTransport(FakeApi(FAKE_PLUMBERS_SCENARIO)))

    # WHEN
    main_window = open_main_window(qtbot, settings, theme_controller, library, environment)

    # THEN
    assert not main_window.header_bar.search_field.isEnabled()


def test_the_search_is_enabled_in_an_open_investigation(
    qtbot: QtBot,
    settings: QSettings,
    theme_controller: ThemeController,
    library: InvestigationLibrary,
) -> None:
    # GIVEN
    environment = environment_answering(httpx.MockTransport(FakeApi(FAKE_PLUMBERS_SCENARIO)))
    main_window = open_main_window(qtbot, settings, theme_controller, library, environment)

    # WHEN
    main_window.open_investigation(INVESTIGATION_NAME)

    # THEN
    assert main_window.header_bar.search_field.isEnabled()
    assert main_window.header_bar.search_button.isEnabled()


def test_leaving_the_investigation_empties_and_disables_the_search(
    qtbot: QtBot, main_window: MainWindow
) -> None:
    # GIVEN
    search_for(qtbot, main_window, "lilas")

    # WHEN
    main_window.show_home()

    # THEN
    assert not main_window.header_bar.search_field.isEnabled()
    assert main_window.header_bar.search_field.text() == ""
    assert not main_window.search_popup.isVisible()


def test_results_appear_as_the_user_types(qtbot: QtBot, main_window: MainWindow) -> None:
    # GIVEN
    field = main_window.header_bar.search_field

    # WHEN
    QTest.keyClicks(field, "lilas")

    # THEN
    assert main_window.register_search.delay.isActive()
    qtbot.waitUntil(lambda: len(main_window.search_popup.rows) == 3, timeout=WAIT_MILLISECONDS)
    assert main_window.search_popup.isVisible()
    assert field.hasFocus()


def test_fewer_than_three_characters_do_not_search(main_window: MainWindow) -> None:
    # WHEN
    QTest.keyClicks(main_window.header_bar.search_field, "li")

    # THEN
    assert not main_window.register_search.delay.isActive()
    assert not main_window.search_popup.isVisible()


def test_down_does_not_open_the_list_of_a_short_query(main_window: MainWindow) -> None:
    # GIVEN
    QTest.keyClicks(main_window.header_bar.search_field, "li")

    # WHEN
    press(main_window, Qt.Key.Key_Down)

    # THEN
    assert not main_window.search_popup.isVisible()


def test_enter_with_a_short_query_explains_the_minimum(
    main_window: MainWindow, heard: list[Announcement]
) -> None:
    # GIVEN
    main_window.header_bar.search_field.setText("ab")

    # WHEN
    press(main_window, Qt.Key.Key_Return)

    # THEN
    popup = main_window.search_popup
    assert popup.isVisible()
    expected = "Saisissez au moins 3 caractères pour rechercher."
    assert popup.message_label.text() == expected
    assert popup.message_label.property("tone") == "problem"
    assert heard == [(expected, announcements.ASSERTIVE)]


def test_enter_searches_at_once_and_shows_each_result(
    qtbot: QtBot, main_window: MainWindow, heard: list[Announcement]
) -> None:
    # GIVEN
    main_window.header_bar.search_field.setText("lilas")

    # WHEN
    press(main_window, Qt.Key.Key_Return)

    # THEN
    popup = main_window.search_popup
    assert popup.message_label.text() == SEARCHING_TEXT
    wait_for_results(qtbot, main_window)
    assert popup.count_label.text() == "3 résultats dans le registre national"
    assert popup.hint_label.text() == NAVIGATION_HINT
    assert titles(main_window) == ["ACME PLOMBERIE", "DUPONT SERVICES", "LILAS BOULANGERIE"]
    dupont = popup.rows[1]
    assert dupont.status_label.text() == "Fermée"
    assert dupont.status_label.property("tone") == "badge-closed"
    assert dupont.details_label.text() == (
        "222 222 222 · NAF 43.22A · 31000 TOULOUSE · créée le 02/04/2019"
    )
    assert not dupont.in_investigation_label.isVisible()
    assert dupont.action_button.text() == "Ajouter"
    assert dupont.action_button.accessibleName() == "Ajouter DUPONT SERVICES"
    assert popup.rows[0].property("current") is True
    assert heard == [("3 résultats dans le registre national.", announcements.POLITE)]
    assert interactive_widgets_without_accessible_name(main_window) == []


def test_a_search_without_result_says_so(qtbot: QtBot, main_window: MainWindow) -> None:
    # WHEN
    search_for(qtbot, main_window, "introuvable")

    # THEN
    popup = main_window.search_popup
    assert popup.count_label.text() == "Aucun résultat dans le registre national"
    assert not popup.list_area.isVisible()
    assert not popup.hint_label.isVisible()


def test_the_list_opens_below_the_search_field(qtbot: QtBot, main_window: MainWindow) -> None:
    # WHEN
    search_for(qtbot, main_window, "lilas")

    # THEN
    field = main_window.header_bar.search_field
    field_bottom = field.mapTo(main_window, QPoint(0, field.height())).y()
    assert main_window.search_popup.y() > field_bottom
    assert main_window.search_popup.width() >= field.width()


def test_the_list_stays_inside_a_narrower_window(qtbot: QtBot, main_window: MainWindow) -> None:
    # GIVEN
    search_for(qtbot, main_window, "lilas")

    # WHEN
    main_window.resize(main_window.width() - 100, main_window.height())

    # THEN
    popup = main_window.search_popup
    assert popup.x() + popup.width() <= main_window.width()


def test_down_moves_through_the_results_up_to_the_last(
    qtbot: QtBot, main_window: MainWindow
) -> None:
    # GIVEN
    search_for(qtbot, main_window, "lilas")

    # WHEN
    press(main_window, Qt.Key.Key_Down)
    press(main_window, Qt.Key.Key_Down)
    press(main_window, Qt.Key.Key_Down)

    # THEN
    popup = main_window.search_popup
    assert popup.current_index == 2
    assert [row.property("current") for row in popup.rows] == [False, False, True]


def test_arrows_move_through_the_results_and_are_announced(
    qtbot: QtBot, main_window: MainWindow, heard: list[Announcement]
) -> None:
    # GIVEN
    search_for(qtbot, main_window, "lilas")
    press(main_window, Qt.Key.Key_Down)
    press(main_window, Qt.Key.Key_Down)
    heard.clear()

    # WHEN
    press(main_window, Qt.Key.Key_Up)

    # THEN
    assert main_window.search_popup.current_index == 1
    assert heard == [("DUPONT SERVICES, Fermée, 2 sur 3", announcements.POLITE)]


def test_the_position_of_a_result_gives_its_name_its_status_and_its_rank(
    qtbot: QtBot, main_window: MainWindow
) -> None:
    # GIVEN
    search_for(qtbot, main_window, "lilas")

    # WHEN
    message = position_message(main_window.search_popup.rows[0].result, 1, 3)

    # THEN
    assert message == "ACME PLOMBERIE, Active, 1 sur 3"


def test_escape_closes_the_list(qtbot: QtBot, main_window: MainWindow) -> None:
    # GIVEN
    search_for(qtbot, main_window, "lilas")

    # WHEN
    press(main_window, Qt.Key.Key_Escape)

    # THEN
    assert not main_window.search_popup.isVisible()


def test_down_opens_the_closed_list_again(qtbot: QtBot, main_window: MainWindow) -> None:
    # GIVEN
    search_for(qtbot, main_window, "lilas")
    press(main_window, Qt.Key.Key_Escape)
    press(main_window, Qt.Key.Key_Escape)

    # WHEN
    press(main_window, Qt.Key.Key_Down)

    # THEN
    wait_for_results(qtbot, main_window)
    assert main_window.search_popup.isVisible()
    assert len(main_window.search_popup.rows) == 3


def test_leaving_the_search_field_closes_the_list(qtbot: QtBot, main_window: MainWindow) -> None:
    # GIVEN
    search_for(qtbot, main_window, "lilas")

    # WHEN
    main_window.header_bar.breadcrumb.links[0].setFocus()

    # THEN
    assert not main_window.search_popup.isVisible()


def test_a_result_being_added_says_so(qtbot: QtBot, main_window: MainWindow) -> None:
    # GIVEN
    search_for(qtbot, main_window, "lilas")
    press(main_window, Qt.Key.Key_Down)

    # WHEN
    with qtbot.waitSignal(main_window.register_search.company_added, timeout=WAIT_MILLISECONDS):
        press(main_window, Qt.Key.Key_Return)
        adding = main_window.search_popup.rows[1].action_button.text()

    # THEN
    assert adding == "Ajout…"


def test_enter_adds_the_current_result_to_the_investigation(
    qtbot: QtBot,
    main_window: MainWindow,
    library: InvestigationLibrary,
    heard: list[Announcement],
) -> None:
    # GIVEN
    search_for(qtbot, main_window, "lilas")
    press(main_window, Qt.Key.Key_Down)
    heard.clear()

    # WHEN
    with qtbot.waitSignal(main_window.register_search.company_added, timeout=WAIT_MILLISECONDS):
        press(main_window, Qt.Key.Key_Return)

    # THEN
    row = main_window.search_popup.rows[1]
    assert entity_identifiers(library) == {"company:222222222"}
    assert row.in_investigation_label.isVisible()
    assert row.action_button.text() == "Voir"
    assert row.action_button.isEnabled()
    assert heard == [(added_message("DUPONT SERVICES"), announcements.POLITE)]
    [notification] = main_window.notification_area.notifications
    assert notification.message == added_message("DUPONT SERVICES")
    assert notification.kind is NotificationKind.SUCCESS
    assert main_window.header_bar.search_field.hasFocus()
    header = main_window.investigation_page.header
    assert header.entity_counter.text() == "1 entité"
    assert header.link_counter.text() == "0 lien"


def test_the_message_of_an_addition_names_the_company() -> None:
    # WHEN
    message = added_message("X")

    # THEN
    assert message == "X a été ajoutée à l'enquête."


def test_a_click_on_add_adds_the_result(
    qtbot: QtBot, main_window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    search_for(qtbot, main_window, "lilas")
    row = main_window.search_popup.rows[2]

    # WHEN
    with qtbot.waitSignal(main_window.register_search.company_added, timeout=WAIT_MILLISECONDS):
        QTest.mouseClick(row.action_button, Qt.MouseButton.LeftButton)

    # THEN
    assert entity_identifiers(library) == {"company:555555555"}
    assert main_window.header_bar.search_field.hasFocus()


def test_a_click_on_a_row_chooses_it_but_not_twice(
    qtbot: QtBot, main_window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    search_for(qtbot, main_window, "lilas")
    row = main_window.search_popup.rows[0]

    # WHEN
    with qtbot.waitSignal(main_window.register_search.company_added, timeout=WAIT_MILLISECONDS):
        QTest.mouseClick(row, Qt.MouseButton.LeftButton)
        main_window.register_search.choose(row)

    # THEN
    assert entity_identifiers(library) == {"company:111111111"}


def test_a_right_click_on_a_row_chooses_nothing(
    qtbot: QtBot, main_window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    search_for(qtbot, main_window, "lilas")
    row = main_window.search_popup.rows[0]

    # WHEN
    QTest.mouseClick(row, Qt.MouseButton.RightButton)

    # THEN
    assert row.action_button.text() == "Ajouter"
    assert entity_identifiers(library) == set()


def add_acme(qtbot: QtBot, main_window: MainWindow) -> None:
    search_for(qtbot, main_window, "lilas")

    with qtbot.waitSignal(main_window.register_search.company_added, timeout=WAIT_MILLISECONDS):
        press(main_window, Qt.Key.Key_Return)


def test_a_result_already_in_the_investigation_says_so(
    qtbot: QtBot, main_window: MainWindow
) -> None:
    # GIVEN
    add_acme(qtbot, main_window)

    # WHEN
    search_for(qtbot, main_window, "plomberie")

    # THEN
    row = main_window.search_popup.rows[0]
    assert row.in_investigation_label.isVisible()
    assert row.action_button.accessibleName() == "Voir ACME PLOMBERIE"


def test_a_result_already_in_the_investigation_is_shown_instead_of_added(
    qtbot: QtBot, main_window: MainWindow
) -> None:
    # GIVEN
    add_acme(qtbot, main_window)
    search_for(qtbot, main_window, "plomberie")

    # WHEN
    with qtbot.waitSignal(main_window.register_search.company_shown) as shown:
        press(main_window, Qt.Key.Key_Return)

    # THEN
    assert shown.args == ["company:111111111", "ACME PLOMBERIE"]
    assert not main_window.search_popup.isVisible()
    page = main_window.investigation_page
    assert page.selected_entity == "company:111111111"
    assert page.graph_view.graph_scene.selected_identifier() == "company:111111111"


@pytest.fixture
def refused_window(
    qtbot: QtBot,
    settings: QSettings,
    theme_controller: ThemeController,
    library: InvestigationLibrary,
) -> Iterator[MainWindow]:
    refusing = httpx.MockTransport(lambda request: httpx.Response(400, json={"erreur": "x"}))
    main_window = open_main_window(
        qtbot, settings, theme_controller, library, environment_answering(refusing)
    )
    main_window.open_investigation(INVESTIGATION_NAME)
    yield main_window
    main_window.register_search.stop()


def test_enter_while_typing_searches_the_new_text_instead_of_choosing(
    qtbot: QtBot, main_window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    search_for(qtbot, main_window, "lilas")
    field = main_window.header_bar.search_field
    QTest.keyClick(field, Qt.Key.Key_Backspace)

    # WHEN
    QTest.keyClick(field, Qt.Key.Key_Return)

    # THEN
    wait_for_results(qtbot, main_window)
    assert entity_identifiers(library) == set()
    assert titles(main_window) == ["ACME PLOMBERIE", "DUPONT SERVICES", "LILAS BOULANGERIE"]


def test_errors_of_the_api_are_shown_in_the_list_in_french(
    qtbot: QtBot, refused_window: MainWindow, heard: list[Announcement]
) -> None:
    # WHEN
    search_for(qtbot, refused_window, "lilas")

    # THEN
    popup = refused_window.search_popup
    assert popup.isVisible()
    assert popup.message_label.text().startswith("Le service ")
    assert "a refusé la requête (erreur 400)" in popup.message_label.text()
    assert popup.message_label.property("tone") == "problem"
    assert popup.rows == []
    assert heard == [(popup.message_label.text(), announcements.ASSERTIVE)]


def test_a_failed_addition_is_notified_as_an_error(
    qtbot: QtBot,
    main_window: MainWindow,
    library: InvestigationLibrary,
    heard: list[Announcement],
) -> None:
    # GIVEN
    search_for(qtbot, main_window, "lilas")
    library.rename(INVESTIGATION_NAME, "ailleurs")
    heard.clear()
    row = main_window.search_popup.rows[0]

    # WHEN
    main_window.register_search.choose(row)

    # THEN
    qtbot.waitUntil(row.action_button.isEnabled, timeout=WAIT_MILLISECONDS)
    expected = f"L'enquête «\u00a0{INVESTIGATION_NAME}\u00a0» est introuvable."
    [notification] = main_window.notification_area.notifications
    assert notification.message == expected
    assert notification.kind is NotificationKind.ERROR
    assert not notification.expiry.isActive()
    assert row.action_button.text() == "Ajouter"
    assert heard == [(expected, announcements.ASSERTIVE)]


def test_results_of_an_abandoned_search_are_ignored(qtbot: QtBot, main_window: MainWindow) -> None:
    # GIVEN
    search_for(qtbot, main_window, "lilas")
    results_before = titles(main_window)

    # WHEN
    main_window.register_search.show_search_failure("ignorée")

    # THEN
    assert titles(main_window) == results_before


def test_closing_the_window_stops_the_collection(qtbot: QtBot, main_window: MainWindow) -> None:
    # GIVEN
    main_window.header_bar.search_field.setText("lilas")
    press(main_window, Qt.Key.Key_Return)
    jobs = list(main_window.register_search.started_jobs)

    # WHEN
    main_window.close()

    # THEN
    assert jobs
    assert not any(job.is_running() for job in jobs)
    assert main_window.register_search.settings is None
