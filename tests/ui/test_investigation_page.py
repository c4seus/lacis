from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from PySide6.QtCore import QModelIndex, QSettings, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from investigation_builder import InvestigationBuilder
from lacis.design.icons import IconFactory
from lacis.storage.collection_log import CollectionLog, LoggedRequest
from lacis.storage.entities import EntityKind
from lacis.storage.investigations import DATABASE_FILE_NAME, InvestigationLibrary
from lacis.storage.notices import NoticeFamily
from lacis.storage.positions import Position, PositionStore
from lacis.storage.responses import ResponseSource
from lacis.ui.data_table import IDENTIFIER_ROLE
from lacis.ui.entity_sheet import EntitySheet
from lacis.ui.graph_list import GraphList
from lacis.ui.investigation_page import (
    COLUMNS_SETTING,
    Counter,
    InvestigationPage,
    noun_for,
)
from lacis.ui.main_window import MainWindow
from lacis.ui.raw_response_dialog import RawResponseDialog
from lacis.ui.review_queue import QueueRow
from sample_investigation import INVESTIGATION_NAME, QUESTION

BURST_DATES = (date(2025, 1, 10), date(2025, 2, 1), date(2025, 3, 15))


@pytest.fixture
def library(library: InvestigationLibrary) -> InvestigationLibrary:
    with library.open(INVESTIGATION_NAME) as opened:
        builder = InvestigationBuilder(opened.connection)
        jean = builder.person("Jean", "DUPONT")
        jean_pierre = builder.person("Jean Pierre", "DUPONT")

        for position, day in enumerate(BURST_DATES):
            builder.mandate(jean, builder.company(f"SOCIETE {position}", day))
        builder.same_person(jean, jean_pierre)

    return library


def counter_texts(page: InvestigationPage) -> list[str]:
    return [counter.text() for counter in page.header.all_counters()]


def test_the_header_shows_the_name_the_question_and_the_counters(
    window: MainWindow,
) -> None:
    # WHEN
    header = window.investigation_page.header

    # THEN
    assert header.name_label.text() == INVESTIGATION_NAME
    assert header.question_label.text() == QUESTION
    assert counter_texts(window.investigation_page) == [
        "5 entités",
        "3 liens",
        "1 homonyme confirmé",
        "1 signal",
    ]
    assert header.signal_counter.number_label.property("tone") == "counter-alert"
    assert header.entity_counter.number_label.property("tone") == "counter"
    assert header.counters.accessibleName() == "Compteurs de l'enquête"
    assert header.counters.accessibleDescription() == (
        "5 entités, 3 liens, 1 homonyme confirmé, 1 signal"
    )


def test_the_header_sits_above_the_screen(window: MainWindow) -> None:
    # WHEN
    page = window.investigation_page

    # THEN
    assert page.header.geometry().top() == 0
    assert page.header.width() == page.width()


def test_counters_update_after_each_change_of_the_investigation(
    window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    with library.open(INVESTIGATION_NAME) as opened:
        builder = InvestigationBuilder(opened.connection)
        builder.person("Lucie", "BERNARD")

    # WHEN
    window.refresh_overview()

    # THEN
    assert counter_texts(window.investigation_page)[0] == "6 entités"


def test_an_invalid_signal_configuration_leaves_the_signal_count_unknown(
    window: MainWindow, isolated_configuration_directory: Path
) -> None:
    # GIVEN
    isolated_configuration_directory.mkdir(parents=True)
    (isolated_configuration_directory / "signals.toml").write_text("[rules.inconnue]\n")

    # WHEN
    window.refresh_overview()

    # THEN
    counter = window.investigation_page.header.signal_counter
    assert counter.text() == "? signaux"
    assert counter.number_label.property("tone") == "counter"
    assert counter.toolTip().startswith("Le fichier ")


def test_an_investigation_removed_meanwhile_is_notified(
    window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    library.rename(INVESTIGATION_NAME, "ailleurs")

    # WHEN
    window.refresh_overview()

    # THEN
    [notification] = window.notification_area.notifications
    assert notification.message == f"L'enquête «\u00a0{INVESTIGATION_NAME}\u00a0» est introuvable."


def test_an_unreadable_investigation_is_notified(
    window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    (library.directory_of(INVESTIGATION_NAME) / DATABASE_FILE_NAME).write_bytes(
        b"pas une base SQLite"
    )

    # WHEN
    window.refresh_overview()

    # THEN
    [notification] = window.notification_area.notifications
    assert notification.message == "La base de données de cette enquête est illisible."


def test_the_search_field_has_the_focus_once_opened(window: MainWindow) -> None:
    # GIVEN
    window.show_home()

    # WHEN
    window.open_investigation(INVESTIGATION_NAME)

    # THEN
    assert window.header_bar.search_field.hasFocus()


def test_the_breadcrumb_leads_back_to_the_investigations(window: MainWindow) -> None:
    # WHEN
    window.header_bar.breadcrumb.links[0].click()

    # THEN
    assert window.pages.currentWidget() is window.home_screen


def test_the_last_step_of_the_breadcrumb_stays_on_the_investigation(
    window: MainWindow,
) -> None:
    # WHEN
    window.follow_breadcrumb(1)

    # THEN
    assert window.pages.currentWidget() is window.investigation_page


def test_the_file_menu_closes_the_investigation(window: MainWindow) -> None:
    # GIVEN
    close_action = window.main_menu_bar.close_investigation_action
    assert close_action.isEnabled()

    # WHEN
    close_action.trigger()

    # THEN
    assert window.current_investigation is None
    assert window.pages.currentWidget() is window.home_screen
    assert not close_action.isEnabled()


def test_refreshing_without_an_investigation_stays_on_the_home_screen(
    window: MainWindow,
) -> None:
    # GIVEN
    window.main_menu_bar.close_investigation_action.trigger()

    # WHEN
    window.refresh_overview()

    # THEN
    assert window.pages.currentWidget() is window.home_screen
    assert window.previous_overview is None


@pytest.mark.parametrize(("count", "text"), [(0, "0 lien"), (1, "1 lien"), (2, "2 liens")])
def test_counts_are_singular_up_to_one(qtbot: QtBot, count: int, text: str) -> None:
    # GIVEN
    counter = Counter("lien", "liens")
    qtbot.addWidget(counter)

    # WHEN
    counter.show_count(count)

    # THEN
    assert counter.text() == text


def test_an_unknown_count_takes_the_plural() -> None:
    # WHEN
    noun = noun_for(None, "signal", "signaux")

    # THEN
    assert noun == "signaux"


def column_widths(page: InvestigationPage) -> list[int]:
    return page.columns.sizes()


def test_the_screen_has_the_queue_the_graph_and_the_details_in_columns(
    window: MainWindow,
) -> None:
    # WHEN
    page = window.investigation_page

    # THEN
    assert [page.columns.widget(index) for index in range(page.columns.count())] == [
        page.queue_column,
        page.graph_area,
        page.details_panel,
    ]
    assert page.columns.geometry().top() == page.header.geometry().bottom() + 1
    assert page.queue_column.summary_label.text() == "1 signal, 0 homonyme, 5 pistes"
    assert page.queue_column.isVisible()
    assert not page.queue_rail.isVisible()


def test_the_columns_match_the_design_target_at_1440_by_900(window: MainWindow) -> None:
    # WHEN
    queue, graph, details = column_widths(window.investigation_page)

    # THEN
    assert queue == pytest.approx(320, abs=20)
    assert details == pytest.approx(420, abs=30)
    assert graph > queue + details - 100


def test_the_columns_stay_usable_at_1024_by_640(qtbot: QtBot, window: MainWindow) -> None:
    # WHEN
    window.resize(1024, 640)

    # THEN
    qtbot.waitUntil(lambda: window.width() == 1024)
    page = window.investigation_page

    for column in (page.queue_column, page.graph_area, page.details_panel):
        assert column.isVisible()
        assert column.width() >= column.minimumWidth()
    assert sum(column_widths(page)) <= page.width()


def shown_page(qtbot: QtBot, settings: QSettings, icon_factory: IconFactory) -> InvestigationPage:
    page = InvestigationPage(settings, icon_factory)
    qtbot.addWidget(page)
    page.resize(1440, 760)
    page.show()

    return page


def test_resized_columns_are_remembered_between_sessions(
    qtbot: QtBot, window: MainWindow, settings: QSettings, icon_factory: IconFactory
) -> None:
    # GIVEN
    page = window.investigation_page
    page.columns.setSizes([400, 600, 440])
    page.columns.splitterMoved.emit(400, 1)
    remembered = page.columns.sizes()
    next_page = InvestigationPage(settings, icon_factory)
    qtbot.addWidget(next_page)
    next_page.resize(page.size())

    # WHEN
    next_page.show()

    # THEN
    assert next_page.columns.sizes() == remembered


def test_an_unreadable_column_state_falls_back_to_the_default_widths(
    qtbot: QtBot, settings: QSettings, icon_factory: IconFactory
) -> None:
    # GIVEN
    settings.setValue(COLUMNS_SETTING, None)
    default = shown_page(qtbot, settings, icon_factory)
    settings.setValue(COLUMNS_SETTING, b"pas un etat")

    # WHEN
    fallback = shown_page(qtbot, settings, icon_factory)

    # THEN
    assert fallback.columns.sizes() == default.columns.sizes()
    assert default.columns.sizes()[0] == pytest.approx(320, abs=20)


def test_the_queue_column_collapses_into_a_rail(window: MainWindow) -> None:
    # GIVEN
    page = window.investigation_page

    # WHEN
    page.queue_column.collapse_button.click()

    # THEN
    assert not page.queue_column.isVisible()
    assert page.queue_rail.isVisible()
    assert page.queue_rail.count_label.text() == "1"
    assert page.queue_rail.expand_button.hasFocus()
    assert page.graph_area.width() > 900


def test_the_rail_expands_into_the_queue_column_again(window: MainWindow) -> None:
    # GIVEN
    page = window.investigation_page
    page.queue_column.collapse_button.click()

    # WHEN
    page.queue_rail.expand_button.click()

    # THEN
    assert page.queue_column.isVisible()
    assert not page.queue_rail.isVisible()
    assert page.queue_column.collapse_button.hasFocus()
    assert page.queue_column.width() == pytest.approx(320, abs=20)


def test_expanding_a_queue_already_expanded_changes_nothing(window: MainWindow) -> None:
    # GIVEN
    page = window.investigation_page

    # WHEN
    page.expand_queue()

    # THEN
    assert page.queue_column.isVisible()
    assert not page.queue_rail.isVisible()


def test_collapsing_a_queue_already_collapsed_changes_nothing(window: MainWindow) -> None:
    # GIVEN
    page = window.investigation_page
    page.collapse_queue()

    # WHEN
    page.collapse_queue()

    # THEN
    assert page.is_queue_collapsed()
    assert page.queue_rail.isVisible()


def test_the_view_menu_offers_to_collapse_the_queue(window: MainWindow) -> None:
    # WHEN
    action = window.main_menu_bar.queue_action

    # THEN
    assert action.isEnabled()
    assert action.isChecked()
    assert action.shortcut() == QKeySequence("Ctrl+1")


def test_the_view_menu_collapses_the_queue(window: MainWindow) -> None:
    # GIVEN
    action = window.main_menu_bar.queue_action

    # WHEN
    action.trigger()

    # THEN
    assert window.investigation_page.is_queue_collapsed()
    assert not action.isChecked()


def test_the_view_menu_follows_the_queue_expanded_from_its_rail(window: MainWindow) -> None:
    # GIVEN
    action = window.main_menu_bar.queue_action
    action.trigger()

    # WHEN
    window.investigation_page.queue_rail.expand_button.click()

    # THEN
    assert action.isChecked()


@pytest.mark.parametrize(
    "name",
    [
        "queue_action",
        "list_action",
        "zoom_in_action",
        "zoom_out_action",
        "fit_action",
        "layout_action",
    ],
)
def test_the_view_menu_is_disabled_once_back_home(window: MainWindow, name: str) -> None:
    # WHEN
    window.show_home()

    # THEN
    assert not getattr(window.main_menu_bar, name).isEnabled()


def test_the_view_menu_offers_the_list_view(window: MainWindow) -> None:
    # WHEN
    action = window.main_menu_bar.list_action

    # THEN
    assert action.isEnabled()
    assert not action.isChecked()
    assert action.shortcut() == QKeySequence("Ctrl+L")


def test_the_view_menu_shows_the_list_view(window: MainWindow) -> None:
    # GIVEN
    page = window.investigation_page

    # WHEN
    window.main_menu_bar.list_action.trigger()

    # THEN
    assert page.is_list_shown()
    assert page.graph_area.list_chip.isChecked()
    assert page.graph_area.graph_list.hasFocus()


def test_the_list_chip_brings_the_graph_back(window: MainWindow) -> None:
    # GIVEN
    page = window.investigation_page
    area = page.graph_area
    action = window.main_menu_bar.list_action
    action.trigger()
    area.list_chip.setFocus()

    # WHEN
    QTest.keyClick(area.list_chip, Qt.Key.Key_Space)

    # THEN
    assert not page.is_list_shown()
    assert not action.isChecked()
    assert area.list_chip.hasFocus()


def test_asking_for_the_view_already_shown_keeps_the_focus(window: MainWindow) -> None:
    # GIVEN
    page = window.investigation_page
    page.graph_area.list_chip.setFocus()

    # WHEN
    page.toggle_list(False)

    # THEN
    assert page.graph_area.list_chip.hasFocus()


@pytest.mark.parametrize("case", [(1, True), (2, False)], ids=["shown", "hidden"])
def test_the_list_view_is_remembered_between_sessions(
    qtbot: QtBot,
    window: MainWindow,
    settings: QSettings,
    icon_factory: IconFactory,
    case: tuple[int, bool],
) -> None:
    # GIVEN
    triggers, shown = case

    for _trigger in range(triggers):
        window.main_menu_bar.list_action.trigger()

    # WHEN
    next_page = InvestigationPage(settings, icon_factory)
    qtbot.addWidget(next_page)

    # THEN
    assert next_page.is_list_shown() is shown
    assert next_page.graph_area.list_chip.isChecked() is shown


def test_a_collapsed_queue_is_remembered_between_sessions(
    qtbot: QtBot, window: MainWindow, settings: QSettings, icon_factory: IconFactory
) -> None:
    # GIVEN
    window.investigation_page.collapse_queue()
    next_page = InvestigationPage(settings, icon_factory)
    qtbot.addWidget(next_page)

    # WHEN
    next_page.show()

    # THEN
    assert next_page.is_queue_collapsed()
    assert next_page.queue_rail.isVisible()


def test_the_collapsed_screen_stays_usable_at_1024_by_640(
    qtbot: QtBot, window: MainWindow
) -> None:
    # GIVEN
    window.resize(1024, 640)
    qtbot.waitUntil(lambda: window.width() == 1024)
    page = window.investigation_page

    # WHEN
    page.collapse_queue()

    # THEN
    assert page.graph_area.width() >= page.graph_area.minimumWidth()
    assert page.details_panel.width() >= page.details_panel.minimumWidth()


def test_the_graph_of_the_investigation_is_drawn(window: MainWindow) -> None:
    # WHEN
    page = window.investigation_page

    # THEN
    assert len(page.graph_view.graph_scene.node_items) == 5
    assert page.graph_area.legend.isVisible()


def test_an_entity_of_the_graph_can_be_selected(window: MainWindow) -> None:
    # GIVEN
    page = window.investigation_page
    jean = next(
        identifier
        for identifier, item in page.graph_view.graph_scene.node_items.items()
        if item.node.label.startswith("Jean") and item.node.severity is not None
    )

    # WHEN
    page.show_entity(jean, "Jean DUPONT")

    # THEN
    assert page.selected_entity == jean
    assert page.graph_view.graph_scene.selected_identifier() == jean


def test_opening_the_investigation_again_clears_the_selection(window: MainWindow) -> None:
    # GIVEN
    page = window.investigation_page
    select_first_company(window)
    window.show_home()

    # WHEN
    window.open_investigation(INVESTIGATION_NAME)

    # THEN
    assert page.selected_entity is None
    assert page.graph_view.graph_scene.selected_identifier() is None


def stored_positions(library: InvestigationLibrary) -> dict[str, Position]:
    with library.open(INVESTIGATION_NAME) as opened:
        return PositionStore(opened.connection).positions()


def test_the_graph_is_laid_out_in_the_background_once_opened(
    window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    scene = window.investigation_page.graph_view.graph_scene

    # WHEN
    positions = stored_positions(library)

    # THEN
    assert set(positions) == set(scene.node_items)

    for identifier, item in scene.node_items.items():
        assert item.node.placed
        assert item.point == (positions[identifier].x, positions[identifier].y)


def test_new_entities_are_laid_out_without_moving_the_others(
    qtbot: QtBot, window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    before = stored_positions(library)
    company = next(identifier for identifier in before if identifier.startswith("company:"))

    with library.open(INVESTIGATION_NAME) as opened:
        builder = InvestigationBuilder(opened.connection)
        newcomer = builder.person("Marie", "MARTIN")
        builder.mandate(newcomer, company)

    # WHEN
    window.refresh_overview()

    # THEN
    assert window.layout_job is not None
    qtbot.waitUntil(lambda: window.layout_job is None)
    after = stored_positions(library)
    assert {identifier: after[identifier] for identifier in before} == before
    item = window.investigation_page.graph_view.graph_scene.node_items[newcomer]
    assert item.node.placed


def test_entities_moved_by_the_investigator_are_remembered(
    qtbot: QtBot, window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    page = window.investigation_page
    identifier = next(iter(page.graph_view.graph_scene.node_items))

    # WHEN
    page.graph_view.entities_moved.emit({identifier: (-300.0, 45.5)})

    # THEN
    qtbot.waitUntil(lambda: not window.move_jobs)
    assert stored_positions(library)[identifier] == Position(-300.0, 45.5, True)


def test_moved_entities_keep_their_place_after_a_refresh(qtbot: QtBot, window: MainWindow) -> None:
    # GIVEN
    page = window.investigation_page
    identifier = next(iter(page.graph_view.graph_scene.node_items))
    page.graph_view.entities_moved.emit({identifier: (-300.0, 45.5)})
    qtbot.waitUntil(lambda: not window.move_jobs)

    # WHEN
    window.refresh_overview()

    # THEN
    assert page.graph_view.graph_scene.node_items[identifier].point == (-300.0, 45.5)


def test_a_move_in_an_investigation_removed_meanwhile_is_notified(
    qtbot: QtBot, window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    page = window.investigation_page
    identifier = next(iter(page.graph_view.graph_scene.node_items))
    library.rename(INVESTIGATION_NAME, "ailleurs")

    # WHEN
    page.graph_view.entities_moved.emit({identifier: (0.0, 0.0)})

    # THEN
    qtbot.waitUntil(lambda: not window.move_jobs)
    [notification] = window.notification_area.notifications
    assert notification.message == f"L'enquête «\u00a0{INVESTIGATION_NAME}\u00a0» est introuvable."


def test_leaving_the_investigation_stops_its_layout(
    window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    with library.open(INVESTIGATION_NAME) as opened:
        opened.connection.execute("DELETE FROM entity_position")
        opened.connection.commit()
    window.refresh_overview()
    job = window.layout_job
    assert job is not None

    # WHEN
    window.show_home()

    # THEN
    assert window.layout_job is None
    assert not job.is_running()


def test_a_move_is_saved_before_leaving_the_investigation(
    window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    page = window.investigation_page
    identifier = next(iter(page.graph_view.graph_scene.node_items))
    page.graph_view.entities_moved.emit({identifier: (12.0, 34.0)})

    # WHEN
    window.show_home()

    # THEN
    assert window.move_jobs == []
    assert stored_positions(library)[identifier] == Position(12.0, 34.0, True)


def test_the_view_menu_offers_the_graph_actions(window: MainWindow) -> None:
    # WHEN
    actions = window.main_menu_bar.graph_actions

    # THEN
    assert all(action.isEnabled() for action in actions)


def test_the_view_menu_zooms_in(window: MainWindow) -> None:
    # GIVEN
    view = window.investigation_page.graph_view
    fitted = view.zoom

    # WHEN
    window.main_menu_bar.zoom_in_action.trigger()

    # THEN
    assert view.zoom > fitted


def test_the_view_menu_zooms_out(window: MainWindow) -> None:
    # GIVEN
    view = window.investigation_page.graph_view
    fitted = view.zoom

    # WHEN
    window.main_menu_bar.zoom_out_action.trigger()

    # THEN
    assert view.zoom < fitted


def test_the_view_menu_fits_the_graph_again(window: MainWindow) -> None:
    # GIVEN
    view = window.investigation_page.graph_view
    fitted = view.zoom
    window.main_menu_bar.zoom_in_action.trigger()

    # WHEN
    window.main_menu_bar.fit_action.trigger()

    # THEN
    assert view.zoom == pytest.approx(fitted)


def test_laying_out_again_keeps_the_moved_entities(
    qtbot: QtBot, window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    page = window.investigation_page
    moved, other = list(page.graph_view.graph_scene.node_items)[:2]
    page.graph_view.entities_moved.emit({moved: (-999.0, -999.0)})
    qtbot.waitUntil(lambda: not window.move_jobs)

    with library.open(INVESTIGATION_NAME) as opened:
        PositionStore(opened.connection).save({other: Position(4321.0, 4321.0)})
    page.graph_view.zoom_in()

    # WHEN
    window.main_menu_bar.layout_action.trigger()

    # THEN
    assert window.layout_job is not None
    qtbot.waitUntil(lambda: window.layout_job is None)
    positions = stored_positions(library)
    assert positions[moved] == Position(-999.0, -999.0, True)
    assert (positions[other].x, positions[other].y) != (4321.0, 4321.0)
    assert page.graph_view.follows_fit


def test_the_layout_button_lays_out_again(qtbot: QtBot, window: MainWindow) -> None:
    # GIVEN
    area = window.investigation_page.graph_area

    # WHEN
    area.zoom_toolbar.layout_button.click()

    # THEN
    assert window.layout_job is not None
    qtbot.waitUntil(lambda: window.layout_job is None)


def queue_rows(window: MainWindow) -> list[QueueRow]:
    return window.investigation_page.queue_column.review_list.rows


def test_the_queue_shows_signals_homonyms_freezes_and_leads(window: MainWindow) -> None:
    # WHEN
    review_list = window.investigation_page.queue_column.review_list

    # THEN
    assert [label.accessibleName() for label in review_list.group_labels] == [
        "Rafale de créations · faible",
        "Homonymes à vérifier",
        "Gels des avoirs à vérifier",
        "Pistes non étendues",
    ]
    assert [label.text() for label in review_list.empty_labels] == [
        "Aucun rapprochement en attente",
        "Registre des gels non téléchargé\u00a0: mettez-le à jour dans la fenêtre Sources du "
        "menu Édition.",
    ]
    assert len(review_list.expand_buttons) == 5


def test_choosing_an_entity_in_the_queue_selects_it_everywhere(
    window: MainWindow,
) -> None:
    # GIVEN
    page = window.investigation_page
    row = queue_rows(window)[0]

    # WHEN
    QTest.mouseClick(row, Qt.MouseButton.LeftButton)

    # THEN
    identifier = row.entity.identifier
    assert page.selected_entity == identifier
    assert page.graph_view.selected_identifier == identifier
    assert row.property("selected")
    details = page.details_panel.entity_sheet.details
    assert details is not None
    assert details.identifier == identifier


def test_clearing_the_selection_of_the_graph_clears_the_queue_and_the_details(
    window: MainWindow,
) -> None:
    # GIVEN
    page = window.investigation_page
    row = queue_rows(window)[0]
    QTest.mouseClick(row, Qt.MouseButton.LeftButton)

    # WHEN
    page.graph_view.graph_scene.select(None)

    # THEN
    assert not row.property("selected")
    assert page.details_panel.entity_sheet.details is None


def add_two_homonyms(window: MainWindow, library: InvestigationLibrary) -> None:
    with library.open(INVESTIGATION_NAME) as opened:
        builder = InvestigationBuilder(opened.connection)
        builder.person("Marie", "DUPONT")
        builder.person("Marie Claire", "DUPONT")
    window.refresh_overview()


def test_choosing_an_entity_hidden_by_a_filter_shows_it_again(
    window: MainWindow,
) -> None:
    # GIVEN
    page = window.investigation_page
    chip = page.graph_area.filter_chip
    chip.kind_actions[EntityKind.COMPANY].setChecked(False)
    lead = next(row for row in queue_rows(window) if row.entity.kind is EntityKind.COMPANY)

    # WHEN
    QTest.mouseClick(lead, Qt.MouseButton.LeftButton)

    # THEN
    assert not chip.graph_filter.is_active
    assert page.graph_view.selected_identifier == lead.entity.identifier


def test_a_homonym_is_decided_in_the_queue(
    window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    add_two_homonyms(window, library)
    review_list = window.investigation_page.queue_column.review_list
    same, _different = review_list.decision_buttons

    # WHEN
    same.click()

    # THEN
    assert window.investigation_page.header.homonym_counter.text() == ("2 homonymes confirmés")
    assert review_list.decision_buttons == []


def test_a_homonym_decided_in_the_queue_can_be_undone(
    window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    add_two_homonyms(window, library)
    review_list = window.investigation_page.queue_column.review_list
    same, _different = review_list.decision_buttons
    same.click()

    # WHEN
    window.main_menu_bar.undo_action.trigger()

    # THEN
    assert len(review_list.decision_buttons) == 2


def test_the_undo_entry_is_disabled_once_back_home(
    window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    add_two_homonyms(window, library)
    same, _different = window.investigation_page.queue_column.review_list.decision_buttons
    same.click()

    # WHEN
    window.show_home()

    # THEN
    assert not window.main_menu_bar.undo_action.isEnabled()


def test_a_lead_is_expanded_from_the_queue(qtbot: QtBot, window: MainWindow) -> None:
    # GIVEN
    review_list = window.investigation_page.queue_column.review_list
    identifier, button = next(iter(review_list.expand_buttons.items()))

    # WHEN
    button.click()

    # THEN
    assert identifier in window.review_actions.expansions
    assert not review_list.expand_buttons[identifier].isEnabled()
    qtbot.waitUntil(lambda: not window.review_actions.expansions, timeout=10_000)
    assert len(window.notification_area.notifications) == 2
    assert review_list.expand_buttons[identifier].isEnabled() or identifier not in (
        review_list.expand_buttons
    )


def sheet_of(window: MainWindow) -> EntitySheet:
    return window.investigation_page.details_panel.entity_sheet


def select_first_company(window: MainWindow) -> str:
    page = window.investigation_page
    company = next(
        node.identifier
        for node in page.graph_view.drawing.nodes
        if node.kind is EntityKind.COMPANY
    )
    page.show_entity(company, "")

    return company


def test_the_details_follow_the_selection(window: MainWindow) -> None:
    # WHEN
    company = select_first_company(window)

    # THEN
    details = sheet_of(window).details
    assert details is not None
    assert details.identifier == company


def test_the_details_stay_on_the_selection_after_a_refresh(window: MainWindow) -> None:
    # GIVEN
    company = select_first_company(window)

    # WHEN
    window.refresh_overview()

    # THEN
    details = sheet_of(window).details
    assert details is not None
    assert details.identifier == company


def test_the_details_of_an_unknown_entity_are_not_shown(window: MainWindow) -> None:
    # GIVEN
    select_first_company(window)

    # WHEN
    window.show_details("company:100000009")

    # THEN
    assert sheet_of(window).details is None


def test_the_raw_response_of_a_source_opens_in_a_dialog(window: MainWindow) -> None:
    # GIVEN
    select_first_company(window)

    # WHEN
    sheet_of(window).source_rows[0].raw_button.click()

    # THEN
    [dialog] = window.findChildren(RawResponseDialog)
    assert dialog.isVisible()
    assert dialog.text_view.toPlainText() == "{}"


def test_a_raw_response_modified_since_its_collection_is_notified(
    window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    select_first_company(window)

    with library.open(INVESTIGATION_NAME) as opened:
        opened.connection.execute("UPDATE response SET body = ?", (b'{"faux": 1}',))
        opened.connection.commit()

    # WHEN
    sheet_of(window).source_rows[0].raw_button.click()

    # THEN
    [notification] = window.notification_area.notifications
    assert "a été modifiée depuis sa collecte" in notification.message
    assert window.findChildren(RawResponseDialog) == []


@pytest.mark.parametrize(
    "show",
    [
        lambda window: window.show_details("company:100000000"),
        lambda window: window.show_raw_response(1),
    ],
    ids=["details", "raw response"],
)
def test_details_of_an_investigation_removed_meanwhile_are_not_shown(
    window: MainWindow, library: InvestigationLibrary, show: Callable[[MainWindow], None]
) -> None:
    # GIVEN
    library.rename(INVESTIGATION_NAME, "ailleurs")

    # WHEN
    show(window)

    # THEN
    [notification] = window.notification_area.notifications
    assert notification.message == f"L'enquête «\u00a0{INVESTIGATION_NAME}\u00a0» est introuvable."


@pytest.mark.parametrize(
    "show",
    [
        lambda window: window.show_details("company:100000000"),
        lambda window: window.show_raw_response(1),
    ],
    ids=["details", "raw response"],
)
def test_nothing_is_shown_once_back_home(
    window: MainWindow, show: Callable[[MainWindow], None]
) -> None:
    # GIVEN
    window.show_home()

    # WHEN
    show(window)

    # THEN
    assert sheet_of(window).details is None
    assert window.findChildren(RawResponseDialog) == []
    assert window.notification_area.notifications == []


def test_copying_from_the_sheet_is_confirmed(window: MainWindow) -> None:
    # GIVEN
    select_first_company(window)

    # WHEN
    sheet_of(window).copy_button.click()

    # THEN
    [notification] = window.notification_area.notifications
    assert notification.message.endswith("copié dans le presse-papiers.")


def test_an_entity_is_expanded_again_from_its_sheet(qtbot: QtBot, window: MainWindow) -> None:
    # GIVEN
    company = select_first_company(window)

    # WHEN
    sheet_of(window).depth_menu.actions()[1].trigger()

    # THEN
    assert company in window.review_actions.expansions
    qtbot.waitUntil(lambda: not window.review_actions.expansions, timeout=10_000)


def test_the_notices_of_a_company_are_refreshed_from_its_sheet(
    qtbot: QtBot, window: MainWindow
) -> None:
    # GIVEN
    company = select_first_company(window)
    sheet = sheet_of(window)
    assert sheet.refresh_button is not None

    # WHEN
    sheet.refresh_button.click()

    # THEN
    assert company in window.review_actions.expansions
    assert sheet.refresh_button is not None
    assert not sheet.refresh_button.isEnabled()
    qtbot.waitUntil(lambda: not window.review_actions.expansions, timeout=10_000)
    messages = [notification.message for notification in window.notification_area.notifications]
    assert messages[0].startswith("Rafraîchissement des annonces de SOCIETE")
    assert messages[-1].startswith("Annonces de SOCIETE")
    assert sheet.refresh_button is not None
    assert sheet.refresh_button.isEnabled()


def test_the_raw_response_of_a_notice_opens_in_a_dialog(
    window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    with library.open(INVESTIGATION_NAME) as opened:
        builder = InvestigationBuilder(opened.connection)
        company = builder.company("SOCIETE ANNONCEE", date(2024, 5, 2))
        builder.notice(company, NoticeFamily.REMOVAL, date(2025, 6, 1), "Radiation")
        opened.connection.commit()
    window.refresh_overview()
    window.investigation_page.show_entity(company, "")
    timeline = sheet_of(window).timeline
    assert timeline is not None

    # WHEN
    timeline.items[0].raw_button.click()

    # THEN
    [dialog] = window.findChildren(RawResponseDialog)
    assert dialog.isVisible()


def test_the_entities_and_the_journal_have_their_own_tabs(window: MainWindow) -> None:
    # WHEN
    tabs = window.investigation_page.details_panel.tabs

    # THEN
    assert [tabs.tabText(index) for index in range(tabs.count())][2:] == ["Entités 5", "Journal"]


def test_choosing_a_row_of_the_entities_table_selects_the_entity_in_the_graph(
    window: MainWindow,
) -> None:
    # GIVEN
    page = window.investigation_page
    entities = page.details_panel.entities_tab
    entities.sort_box.setCurrentText("Nom")

    # WHEN
    entities.table.selectRow(0)

    # THEN
    first = entities.selected_identifier()
    assert first is not None
    assert page.graph_view.selected_identifier == first
    details = sheet_of(window).details
    assert details is not None
    assert details.identifier == first


def test_the_entities_table_follows_the_selection_of_the_graph(window: MainWindow) -> None:
    # WHEN
    company = select_first_company(window)

    # THEN
    entities = window.investigation_page.details_panel.entities_tab
    assert entities.selected_identifier() == company


def test_the_entities_table_keeps_the_selection_after_a_refresh(window: MainWindow) -> None:
    # GIVEN
    company = select_first_company(window)

    # WHEN
    window.refresh_overview()

    # THEN
    entities = window.investigation_page.details_panel.entities_tab
    assert entities.selected_identifier() == company


def entity_rows_of(graph_list: GraphList) -> list[QModelIndex]:
    model = graph_list.model()
    groups = [model.index(row, 0) for row in range(model.rowCount())]

    return [model.index(row, 0, group) for group in groups for row in range(model.rowCount(group))]


def test_moving_in_the_list_view_selects_the_entity_in_the_graph_and_the_details(
    window: MainWindow,
) -> None:
    # GIVEN
    page = window.investigation_page
    graph_list = page.graph_area.graph_list
    first = entity_rows_of(graph_list)[0]

    # WHEN
    graph_list.setCurrentIndex(first)

    # THEN
    identifier = first.data(IDENTIFIER_ROLE)
    assert page.selected_entity == identifier
    assert page.graph_view.selected_identifier == identifier
    details = sheet_of(window).details
    assert details is not None
    assert details.identifier == identifier


def test_moving_to_another_row_of_the_list_view_selects_its_entity(window: MainWindow) -> None:
    # GIVEN
    page = window.investigation_page
    graph_list = page.graph_area.graph_list
    first, second = entity_rows_of(graph_list)[:2]
    graph_list.setCurrentIndex(first)

    # WHEN
    graph_list.setCurrentIndex(second)

    # THEN
    assert page.graph_view.selected_identifier == second.data(IDENTIFIER_ROLE)


def test_the_list_view_keeps_the_selection_after_a_refresh(window: MainWindow) -> None:
    # GIVEN
    graph_list = window.investigation_page.graph_area.graph_list
    second = entity_rows_of(graph_list)[1]
    identifier = second.data(IDENTIFIER_ROLE)
    graph_list.setCurrentIndex(second)

    # WHEN
    window.refresh_overview()

    # THEN
    assert graph_list.selected_identifier() == identifier


def test_the_list_view_follows_the_selection_of_the_graph(window: MainWindow) -> None:
    # WHEN
    company = select_first_company(window)

    # THEN
    graph_list = window.investigation_page.graph_area.graph_list
    assert graph_list.selected_identifier() == company
    assert graph_list.currentIndex().data(IDENTIFIER_ROLE) == company


def test_the_list_view_follows_a_cleared_selection_of_the_graph(window: MainWindow) -> None:
    # GIVEN
    page = window.investigation_page
    select_first_company(window)

    # WHEN
    page.graph_view.graph_scene.select(None)

    # THEN
    assert page.graph_area.graph_list.selected_identifier() is None
    assert page.selected_entity is None


def first_link_of_a_company(window: MainWindow) -> tuple[str, QModelIndex]:
    graph_list = window.investigation_page.graph_area.graph_list
    company = select_first_company(window)
    entity = graph_list.currentIndex()
    graph_list.expand(entity)

    return company, graph_list.model().index(0, 0, entity)


def test_moving_onto_a_link_in_the_list_view_keeps_the_selection(window: MainWindow) -> None:
    # GIVEN
    company, link = first_link_of_a_company(window)

    # WHEN
    window.investigation_page.graph_area.graph_list.setCurrentIndex(link)

    # THEN
    assert window.investigation_page.selected_entity == company


def test_activating_a_link_in_the_list_view_selects_the_entity_it_leads_to(
    window: MainWindow,
) -> None:
    # GIVEN
    page = window.investigation_page
    graph_list = page.graph_area.graph_list
    _company, link = first_link_of_a_company(window)
    target = link.data(IDENTIFIER_ROLE)
    graph_list.setCurrentIndex(link)

    # WHEN
    graph_list.activated.emit(link)

    # THEN
    assert page.selected_entity == target
    assert page.graph_view.selected_identifier == target
    assert graph_list.currentIndex().data(IDENTIFIER_ROLE) == target
    assert graph_list.selected_identifier() == target


def test_the_list_view_hides_what_the_graph_filter_hides(window: MainWindow) -> None:
    # GIVEN
    page = window.investigation_page
    graph_list = page.graph_area.graph_list
    company = select_first_company(window)

    # WHEN
    page.graph_area.filter_chip.kind_actions[EntityKind.COMPANY].setChecked(False)

    # THEN
    shown = [index.data(IDENTIFIER_ROLE) for index in entity_rows_of(graph_list)]
    assert company not in shown
    assert len(shown) == 2
    assert page.selected_entity is None


def test_showing_an_entity_hidden_by_the_filter_clears_the_filter(window: MainWindow) -> None:
    # GIVEN
    page = window.investigation_page
    company = select_first_company(window)
    page.graph_area.filter_chip.kind_actions[EntityKind.COMPANY].setChecked(False)

    # WHEN
    page.show_entity(company, "")

    # THEN
    assert not page.graph_area.filter_chip.graph_filter.is_active
    assert page.graph_area.graph_list.selected_identifier() == company


def log_a_request(library: InvestigationLibrary) -> None:
    with library.open(INVESTIGATION_NAME) as opened:
        (response,) = opened.connection.execute("SELECT MIN(identifier) FROM response").fetchone()
        CollectionLog(opened.connection).record(
            LoggedRequest(
                datetime(2026, 11, 2, 8, 9, 31, tzinfo=UTC),
                ResponseSource.COMPANY_REGISTER,
                "https://recherche-entreprises.api.gouv.fr/search",
                200,
                timedelta(milliseconds=184),
                response_identifier=response,
            )
        )


def test_the_journal_tab_counts_the_logged_requests(
    window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    log_a_request(library)

    # WHEN
    window.refresh_overview()

    # THEN
    panel = window.investigation_page.details_panel
    assert panel.tabs.tabText(panel.journal_index) == "Journal 1"


def test_the_raw_response_of_a_logged_request_opens_in_a_dialog(
    window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    log_a_request(library)
    window.refresh_overview()
    journal = window.investigation_page.details_panel.journal_tab
    journal.table.selectRow(0)

    # WHEN
    journal.raw_button.click()

    # THEN
    [dialog] = window.findChildren(RawResponseDialog)
    assert dialog.isVisible()
