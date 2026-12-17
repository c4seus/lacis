import sqlite3
from dataclasses import replace

import pytest
from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QAccessible, QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QWidget
from pytestqt.qtbot import QtBot

from accessibility_checks import interactive_widgets_without_accessible_name, interface_of, press
from freeze_registers import PUBLISHED_AT, listed_company
from graph_scenario import PlumbersScenario, phoenix_report, plumbers_scenario
from investigation_builder import InvestigationBuilder
from lacis.collectors.freeze_records import frozen_record
from lacis.design.icons import IconFactory
from lacis.details import EntityDetails, entity_details
from lacis.signals.signal import Severity
from lacis.storage.finances import FinancialYear
from lacis.storage.freeze_decisions import FreezeDecision, FreezeDecisionStore
from lacis.storage.notes import NoteStore
from lacis.ui.entity_sheet import (
    DEPTH_MENU_HINT,
    LINK_ROLE_WIDTH,
    EntitySheet,
    LinkRow,
    RoleLabel,
    SectionTitle,
)
from lacis.ui.flow_layout import FlowLayout
from lacis.ui.raw_response_dialog import RawResponseDialog


@pytest.fixture
def builder(investigation_connection: sqlite3.Connection) -> InvestigationBuilder:
    return InvestigationBuilder(investigation_connection)


@pytest.fixture
def scenario(builder: InvestigationBuilder) -> PlumbersScenario:
    return plumbers_scenario(builder)


@pytest.fixture
def opened_urls() -> list[QUrl]:
    return []


@pytest.fixture
def sheet(qtbot: QtBot, icon_factory: IconFactory, opened_urls: list[QUrl]) -> EntitySheet:
    sheet = EntitySheet(icon_factory, open_url=opened_urls.append)
    qtbot.addWidget(sheet)
    sheet.resize(420, 900)
    sheet.show()

    return sheet


def details_of(
    builder: InvestigationBuilder, scenario: PlumbersScenario, identifier: str
) -> EntityDetails:
    details = entity_details(builder.connection, identifier, phoenix_report(scenario))
    assert details is not None

    return details


def shown(
    sheet: EntitySheet,
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
    identifier: str,
) -> EntityDetails:
    details = details_of(builder, scenario, identifier)
    sheet.show_details(details)

    return details


def test_an_empty_sheet_waits_for_a_selection(sheet: EntitySheet) -> None:
    # WHEN
    details = sheet.details

    # THEN
    assert details is None
    assert sheet.empty_label.text() == "La fiche de l'entité sélectionnée s'affichera ici."
    assert sheet.accessibleName() == "Fiche de l'entité"


def test_a_company_sheet_shows_its_head(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    details = shown(sheet, builder, scenario, scenario.dupont_services)

    # THEN
    assert sheet.kind_label.text() == "Entreprise"
    assert [label.text() for label in sheet.badge_labels] == ["Fermée"]
    assert sheet.badge_labels[0].property("tone") == "badge-closed"
    assert sheet.name_label.text() == "DUPONT SERVICES"
    assert [label.text() for label in sheet.fact_labels] == list(details.facts)
    assert sheet.expand_button.text() == "Étendre"
    assert sheet.expand_button.isVisible()
    assert sheet.directory_button.isVisible()
    assert sheet.copy_button.text() == "Copier le SIREN"
    assert not sheet.expanded_label.isVisible()


def test_an_expanded_entity_offers_to_expand_it_again(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    jean = builder.person("Jean", "DUPONT", expanded=True)

    # WHEN
    shown(sheet, builder, scenario, jean)

    # THEN
    assert sheet.expand_button.text() == "Étendre à nouveau"
    assert sheet.expanded_label.isVisible()
    assert sheet.expanded_label.text().startswith("Étendue le ")


@pytest.mark.parametrize(
    "expected",
    [
        ("acme_office", "Établissement", False, True),
        ("jean", "Personne", True, True),
        ("address", "Adresse", True, True),
        ("invest", "Entreprise étrangère", False, False),
    ],
)
def test_each_kind_has_its_sheet(
    sheet: EntitySheet,
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
    expected: tuple[str, str, bool, bool],
) -> None:
    # GIVEN
    entity, kind_label, expandable, with_directory = expected

    # WHEN
    shown(sheet, builder, scenario, getattr(scenario, entity))

    # THEN
    assert sheet.kind_label.text() == kind_label
    assert sheet.expand_button.isVisible() is expandable
    assert sheet.directory_button.isVisible() is with_directory


def test_the_depth_menu_offers_three_depths(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    shown(sheet, builder, scenario, scenario.dupont_services)

    # WHEN
    texts = [action.text() for action in sheet.depth_menu.actions()]

    # THEN
    assert texts == ["Profondeur 1", "Profondeur 2", "Profondeur 3"]


def chosen_entities(sheet: EntitySheet) -> list[str]:
    chosen: list[str] = []
    sheet.entity_chosen.connect(chosen.append)

    return chosen


def test_the_depth_menu_chooses_how_far_to_expand(
    qtbot: QtBot, sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    shown(sheet, builder, scenario, scenario.dupont_services)

    # WHEN
    with qtbot.waitSignal(sheet.expansion_requested) as requested:
        sheet.depth_menu.actions()[2].trigger()

    # THEN
    assert requested.args == [scenario.dupont_services, "DUPONT SERVICES", 3, False]


def test_the_expand_button_expands_to_the_first_depth(
    qtbot: QtBot, sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    shown(sheet, builder, scenario, scenario.dupont_services)

    # WHEN
    with qtbot.waitSignal(sheet.expansion_requested) as requested:
        sheet.expand_button.click()

    # THEN
    assert requested.args == [scenario.dupont_services, "DUPONT SERVICES", 1, False]


@pytest.mark.parametrize(
    "keys",
    [
        (Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier),
        (Qt.Key.Key_Menu, Qt.KeyboardModifier.NoModifier),
    ],
)
def test_the_keyboard_opens_the_depth_menu(
    qtbot: QtBot,
    sheet: EntitySheet,
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
    keys: tuple[Qt.Key, Qt.KeyboardModifier],
) -> None:
    # GIVEN
    shown(sheet, builder, scenario, scenario.dupont_services)
    menu = sheet.depth_menu

    def choose_the_second_depth() -> None:
        QTest.keyClick(menu, Qt.Key.Key_Down)
        QTest.keyClick(menu, Qt.Key.Key_Down)
        QTest.keyClick(menu, Qt.Key.Key_Return)

    menu.aboutToShow.connect(lambda: QTimer.singleShot(0, choose_the_second_depth))

    # WHEN
    with qtbot.waitSignal(sheet.expansion_requested) as requested:
        QTest.keyClick(sheet.expand_button, *keys)

    # THEN
    assert requested.args == [scenario.dupont_services, "DUPONT SERVICES", 2, False]
    assert not menu.isVisible()


def test_other_keys_leave_the_depth_menu_closed(
    qtbot: QtBot, sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    shown(sheet, builder, scenario, scenario.dupont_services)

    # WHEN
    with qtbot.assertNotEmitted(sheet.depth_menu.aboutToShow):
        QTest.keyClick(sheet.expand_button, Qt.Key.Key_Down)
        QTest.keyClick(sheet.expand_button, Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)

    # THEN
    assert not sheet.depth_menu.isVisible()


def test_the_expand_button_tells_how_to_open_the_depth_menu(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    shown(sheet, builder, scenario, scenario.dupont_services)

    # WHEN
    description = sheet.expand_button.accessibleDescription()

    # THEN
    assert description == DEPTH_MENU_HINT


def test_expanding_again_refreshes_the_entity(
    qtbot: QtBot, sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    jean = builder.person("Jean", "DUPONT", expanded=True)
    shown(sheet, builder, scenario, jean)

    # WHEN
    with qtbot.waitSignal(sheet.expansion_requested) as requested:
        sheet.depth_menu.actions()[1].trigger()

    # THEN
    assert requested.args == [jean, "Jean DUPONT", 2, True]


def test_the_directory_link_opens_the_entity_page(
    sheet: EntitySheet,
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
    opened_urls: list[QUrl],
) -> None:
    # GIVEN
    details = shown(sheet, builder, scenario, scenario.dupont_services)

    # WHEN
    sheet.directory_button.click()

    # THEN
    assert opened_urls == [QUrl(details.directory_url)]


def test_copying_puts_the_identifier_in_the_clipboard(
    qtbot: QtBot, sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    details = shown(sheet, builder, scenario, scenario.dupont_services)

    # WHEN
    with qtbot.waitSignal(sheet.copied) as copied:
        sheet.copy_button.click()

    # THEN
    assert QGuiApplication.clipboard().text() == details.copy_value
    assert copied.args == [f"«\u00a0{details.copy_value}\u00a0» copié dans le presse-papiers."]


def test_actions_without_an_entity_do_nothing(
    qtbot: QtBot, sheet: EntitySheet, opened_urls: list[QUrl]
) -> None:
    # WHEN
    with qtbot.assertNotEmitted(sheet.expansion_requested), qtbot.assertNotEmitted(sheet.copied):
        sheet.expand(1)
        sheet.copy()
        sheet.open_directory()

    # THEN
    assert opened_urls == []


def test_the_signals_name_the_entities_that_justify_them(
    qtbot: QtBot, sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    shown(sheet, builder, scenario, scenario.dupont_services)

    # THEN
    [card] = sheet.signal_cards
    assert card.property("severity") == "high"
    assert card.severity_badge.text() == "Forte"
    assert card.severity_badge.property("tone") == "badge-high"
    assert card.title_label.text() == "Schéma phénix"
    assert card.score_label.text() == "score 0,85"
    assert [chip.label.text() for chip in card.chips] == [
        "ACME PLOMBERIE",
        "Jean DUPONT",
        "Jean Pierre DUPONT",
    ]
    assert card.chips[0].accessibleName() == "Sélectionner ACME PLOMBERIE"
    assert sheet.section_titles[0].accessibleName() == "Signaux d'alerte, 1"


def test_clicking_a_justifying_entity_selects_it(
    qtbot: QtBot, sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    shown(sheet, builder, scenario, scenario.dupont_services)
    chip = sheet.signal_cards[0].chips[0]

    # WHEN
    with qtbot.waitSignal(sheet.entity_chosen) as chosen:
        QTest.mouseClick(chip, Qt.MouseButton.LeftButton)

    # THEN
    assert chosen.args == [scenario.acme]


@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Space])
def test_a_justifying_entity_is_selected_with_the_keyboard(
    qtbot: QtBot,
    sheet: EntitySheet,
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
    key: Qt.Key,
) -> None:
    # GIVEN
    shown(sheet, builder, scenario, scenario.dupont_services)
    chip = sheet.signal_cards[0].chips[0]

    # WHEN
    with qtbot.waitSignal(sheet.entity_chosen) as chosen:
        QTest.keyClick(chip, key)

    # THEN
    assert chosen.args == [scenario.acme]


def test_other_keys_and_buttons_leave_a_justifying_entity_alone(
    qtbot: QtBot, sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    shown(sheet, builder, scenario, scenario.dupont_services)
    chip = sheet.signal_cards[0].chips[0]
    chosen = chosen_entities(sheet)

    # WHEN
    QTest.keyClick(chip, Qt.Key.Key_A)
    QTest.mouseClick(chip, Qt.MouseButton.RightButton)
    qtbot.wait(10)

    # THEN
    assert chosen == []


def test_a_justifying_entity_is_reached_with_the_tab_key(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    shown(sheet, builder, scenario, scenario.dupont_services)

    # WHEN
    policy = sheet.signal_cards[0].chips[0].focusPolicy()

    # THEN
    assert policy & Qt.FocusPolicy.TabFocus


def test_the_links_of_the_entity_are_listed(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    shown(sheet, builder, scenario, scenario.dupont_services)

    # THEN
    assert [(row.role_label.text(), row.chip.label.text()) for row in sheet.link_rows] == [
        ("Président", "Jean DUPONT"),
        ("Siège social", "12 RUE DES LILAS 31000 TOULOUSE"),
        ("Établissement", "Siège — TOULOUSE"),
    ]
    closed = sheet.link_rows[2]
    assert [label.text() for label in closed.findChildren(QLabel)].count("Fermé") == 1


def test_clicking_a_link_selects_its_entity(
    qtbot: QtBot, sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    shown(sheet, builder, scenario, scenario.dupont_services)

    # WHEN
    with qtbot.waitSignal(sheet.entity_chosen) as chosen:
        QTest.mouseClick(sheet.link_rows[0].chip, Qt.MouseButton.LeftButton)

    # THEN
    assert chosen.args == [scenario.jean]


def test_the_sources_show_their_date_and_fingerprint(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    details = shown(sheet, builder, scenario, scenario.dupont_services)

    # THEN
    [row] = sheet.source_rows
    [source] = details.sources
    assert row.name_label.text() == "Recherche d'entreprises"
    assert row.date_label.text() == source.written_date
    assert row.fingerprint_label.text() == f"Empreinte SHA-256 {source.short_fingerprint}"
    assert row.fingerprint_label.toolTip() == source.fingerprint
    assert sheet.section_titles[-1].accessibleName() == "Provenance, 1 réponse"


def test_the_raw_button_of_a_source_asks_for_its_raw_response(
    qtbot: QtBot, sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    details = shown(sheet, builder, scenario, scenario.dupont_services)
    [row] = sheet.source_rows

    # WHEN
    with qtbot.waitSignal(sheet.raw_requested) as requested:
        row.raw_button.click()

    # THEN
    assert requested.args == [details.sources[0].response_identifier]


@pytest.mark.parametrize("severity", [Severity.MEDIUM, Severity.LOW])
def test_medium_and_low_signals_have_their_own_colour(
    sheet: EntitySheet,
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
    severity: Severity,
) -> None:
    # GIVEN
    details = details_of(builder, scenario, scenario.dupont_services)
    card = replace(details.signals[0], severity=severity)

    # WHEN
    sheet.show_details(replace(details, signals=(card,)))

    # THEN
    assert sheet.signal_cards[0].property("severity") == severity.value


def test_an_entity_without_signals_links_or_sources_shows_its_annotations(
    sheet: EntitySheet, builder: InvestigationBuilder
) -> None:
    # GIVEN
    lonely = builder.address("1 PLACE DU CAPITOLE 31000 TOULOUSE")
    builder.connection.execute("DELETE FROM entity_source")
    details = entity_details(builder.connection, lonely, None)
    assert details is not None

    # WHEN
    sheet.show_details(details)

    # THEN
    assert [title.title for title in sheet.section_titles] == ["Verdict", "Notes", "Tags"]
    assert not sheet.facts.isVisible()


def test_a_flow_layout_wants_the_size_of_its_visible_widgets_and_margins(qtbot: QtBot) -> None:
    # GIVEN
    _container, layout, label = wrapping_label_layout(qtbot)

    # WHEN
    hint = layout.sizeHint()

    # THEN
    assert hint == QSize(label.sizeHint().width() + 6, label.sizeHint().height() + 4)


def wrapping_label_layout(qtbot: QtBot) -> tuple[QWidget, FlowLayout, QLabel]:
    container = QWidget()
    qtbot.addWidget(container)
    layout = FlowLayout(container)
    layout.setContentsMargins(3, 2, 3, 2)
    label = QLabel("Société civile immobilière des plombiers du 12 rue des Lilas", container)
    label.setWordWrap(True)
    hidden = QLabel("Masqué", container)
    hidden.hide()
    layout.addWidget(label)
    layout.addWidget(hidden)

    return container, layout, label


def test_a_flow_layout_is_as_high_as_its_wrapped_widget(qtbot: QtBot) -> None:
    # GIVEN
    _container, layout, label = wrapping_label_layout(qtbot)

    # WHEN
    height = layout.heightForWidth(106)

    # THEN
    assert height == label.heightForWidth(100) + 4
    assert label.heightForWidth(100) > label.sizeHint().height()


def test_a_flow_layout_narrows_a_wrapping_widget_to_its_width(qtbot: QtBot) -> None:
    # GIVEN
    container, layout, label = wrapping_label_layout(qtbot)

    # WHEN
    container.resize(106, layout.heightForWidth(106))
    container.show()

    # THEN
    assert label.width() == 100


def test_an_empty_flow_layout_wants_no_room() -> None:
    # WHEN
    hint = FlowLayout().sizeHint()

    # THEN
    assert hint == QSize(0, 0)


def test_a_flow_layout_holds_its_widgets_on_one_line_at_best(qtbot: QtBot) -> None:
    # GIVEN
    _container, layout, _labels = six_labels_layout(qtbot)

    # WHEN
    hint = layout.sizeHint()

    # THEN
    assert hint == QSize(6 * 60 + 5 * 4, 20)
    assert layout.count() == 6
    assert layout.heightForWidth(1000) == 20


def six_labels_layout(qtbot: QtBot) -> tuple[QWidget, FlowLayout, list[QLabel]]:
    container = QWidget()
    qtbot.addWidget(container)
    layout = FlowLayout(container, horizontal_spacing=4, vertical_spacing=2)
    labels = [QLabel(f"Élément {index}", container) for index in range(6)]

    for label in labels:
        label.setFixedSize(60, 20)
        layout.addWidget(label)

    return container, layout, labels


def test_a_flow_layout_needs_the_width_of_its_widest_widget(qtbot: QtBot) -> None:
    # GIVEN
    _container, layout, _labels = six_labels_layout(qtbot)

    # WHEN
    minimum = layout.minimumSize()

    # THEN
    assert minimum.width() == 60
    assert layout.expandingDirections() == Qt.Orientation(0)


def test_a_flow_layout_wraps_its_widgets(qtbot: QtBot) -> None:
    # GIVEN
    _container, layout, _labels = six_labels_layout(qtbot)

    # WHEN
    height = layout.heightForWidth(130)

    # THEN
    assert height == 3 * 20 + 2 * 2


def test_a_wrapped_widget_goes_to_the_next_line(qtbot: QtBot) -> None:
    # GIVEN
    container, _layout, labels = six_labels_layout(qtbot)

    # WHEN
    container.resize(130, 64)
    container.show()

    # THEN
    assert labels[2].y() == 22


def test_a_flow_layout_has_no_item_past_its_end(qtbot: QtBot) -> None:
    # GIVEN
    _container, layout, _labels = six_labels_layout(qtbot)

    # WHEN
    found = (layout.itemAt(9), layout.takeAt(9))

    # THEN
    assert found == (None, None)


def test_a_widget_taken_from_a_flow_layout_leaves_it(qtbot: QtBot) -> None:
    # GIVEN
    _container, layout, _labels = six_labels_layout(qtbot)

    # WHEN
    taken = layout.takeAt(0)

    # THEN
    assert taken is not None
    assert layout.count() == 5


def test_a_hidden_widget_takes_no_room_in_a_flow_layout(qtbot: QtBot) -> None:
    # GIVEN
    _container, layout, labels = six_labels_layout(qtbot)
    labels[0].hide()
    labels[1].hide()

    # WHEN
    height = layout.heightForWidth(130)

    # THEN
    assert height == 2 * 20 + 2


def test_the_raw_response_dialog_shows_the_text(qtbot: QtBot) -> None:
    # WHEN
    dialog = RawResponseDialog(7, '{\n  "nom": "ACME"\n}')
    qtbot.addWidget(dialog)

    # THEN
    assert dialog.windowTitle() == "Réponse brute n° 7"
    assert dialog.text_view.toPlainText() == '{\n  "nom": "ACME"\n}'
    assert dialog.text_view.isReadOnly()
    assert dialog.text_view.accessibleName() == "Contenu de la réponse"


def test_a_person_sheet_lists_its_decisions(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    shown(sheet, builder, scenario, scenario.jean)

    # THEN
    assert "DÉCISIONS D'HOMONYMIE" in [title.title_label.text() for title in sheet.section_titles]
    [row] = sheet.decision_rows
    assert row.text_label.text() == "Même personne que"
    assert row.chip.reference.identifier == scenario.jean_pierre
    assert row.withdraw_button.accessibleName().startswith(
        "Retirer la décision\u00a0: même personne que Jean Pierre DUPONT, décision prise le "
    )
    assert interactive_widgets_without_accessible_name(sheet) == []


def test_a_decision_is_withdrawn_with_the_keyboard(
    qtbot: QtBot, sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    shown(sheet, builder, scenario, scenario.jean)
    [row] = sheet.decision_rows
    row.withdraw_button.setFocus()

    # WHEN
    with qtbot.waitSignal(sheet.decision_withdrawal_requested) as withdrawal:
        QTest.keyClick(row.withdraw_button, Qt.Key.Key_Space)

    # THEN
    assert withdrawal.args == [
        (scenario.jean, scenario.jean_pierre),
        ("Jean DUPONT", "Jean Pierre DUPONT"),
    ]


def test_a_company_sheet_lists_no_decision(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    shown(sheet, builder, scenario, scenario.acme)

    # THEN
    assert sheet.decision_rows == []


def test_the_provenance_of_a_link_is_named_and_closed(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    shown(sheet, builder, scenario, scenario.dupont_services)

    # THEN
    row = sheet.link_rows[0]
    assert row.provenance_button.accessibleName() == (
        "Provenance du lien Président Jean DUPONT\u00a0: 1 réponse"
    )
    assert not row.provenance.isVisibleTo(sheet)


def opened_provenance(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> LinkRow:
    shown(sheet, builder, scenario, scenario.dupont_services)
    row = sheet.link_rows[0]
    row.provenance_button.setFocus()
    QTest.keyClick(row.provenance_button, Qt.Key.Key_Space)

    return row


def test_the_provenance_of_a_link_opens_with_the_keyboard(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    shown(sheet, builder, scenario, scenario.dupont_services)
    row = sheet.link_rows[0]
    row.provenance_button.setFocus()

    # WHEN
    QTest.keyClick(row.provenance_button, Qt.Key.Key_Space)

    # THEN
    assert row.provenance_button.isChecked()
    assert row.provenance.isVisibleTo(sheet)
    [source] = row.source_rows
    assert source.raw_button.isVisibleTo(sheet)
    assert source.fingerprint_label.text().startswith("Empreinte SHA-256 ")


def test_the_raw_response_of_a_link_opens_with_the_keyboard(
    qtbot: QtBot, sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    [source] = opened_provenance(sheet, builder, scenario).source_rows

    # WHEN
    with qtbot.waitSignal(sheet.raw_requested) as requested:
        QTest.keyClick(source.raw_button, Qt.Key.Key_Space)

    # THEN
    assert requested.args == [source.line.response_identifier]


def test_the_provenance_of_a_link_closes_with_the_keyboard(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    row = opened_provenance(sheet, builder, scenario)

    # WHEN
    QTest.keyClick(row.provenance_button, Qt.Key.Key_Space)

    # THEN
    assert not row.provenance.isVisibleTo(sheet)


def test_a_same_person_link_comes_from_the_decision_of_the_investigator(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    shown(sheet, builder, scenario, scenario.jean)

    # THEN
    [row] = [row for row in sheet.link_rows if row.line.role == "Même personne"]
    assert row.source_rows == []
    assert row.decision_label.text().startswith("Décision de l'enquêteur, le ")
    assert row.provenance_button.text() == "Provenance · Décision"
    assert row.provenance_button.accessibleName() == (
        "Provenance du lien Même personne Jean Pierre DUPONT\u00a0: Décision de l'enquêteur"
    )
    assert interactive_widgets_without_accessible_name(sheet) == []


def test_a_reference_chip_is_a_link_to_an_entity_of_some_kind(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    shown(sheet, builder, scenario, scenario.dupont_services)

    # WHEN
    interface = interface_of(sheet.signal_cards[0].chips[1])

    # THEN
    assert interface.role() is QAccessible.Role.Link
    assert interface.text(QAccessible.Text.Name) == "Sélectionner Jean DUPONT"
    assert interface.text(QAccessible.Text.Description) == "personne"
    assert interface.state().focusable


def test_pressing_a_reference_chip_selects_its_entity(
    qtbot: QtBot, sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    shown(sheet, builder, scenario, scenario.dupont_services)
    chip = sheet.signal_cards[0].chips[1]

    # WHEN
    with qtbot.waitSignal(sheet.entity_chosen) as chosen:
        press(chip)

    # THEN
    assert chosen.args == [scenario.jean]


def test_a_signal_card_is_a_group_with_its_explanation_and_score(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    shown(sheet, builder, scenario, scenario.dupont_services)

    # THEN
    [card] = sheet.signal_cards
    interface = interface_of(card)
    assert interface.role() is QAccessible.Role.Grouping
    assert interface.text(QAccessible.Text.Name) == "Schéma phénix, sévérité forte"
    assert interface.text(QAccessible.Text.Description) == card.card.explanation
    assert interface.text(QAccessible.Text.Value) == "score 0,85"
    score = interface_of(card.score_label)
    assert score.role() is QAccessible.Role.StaticText
    assert score.text(QAccessible.Text.Name) == "Score"
    assert score.text(QAccessible.Text.Value) == "0,85"


def test_the_provenance_button_of_a_link_is_an_expandable_button(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    shown(sheet, builder, scenario, scenario.dupont_services)

    # WHEN
    interface = interface_of(sheet.link_rows[0].provenance_button)

    # THEN
    assert interface.role() is QAccessible.Role.Button
    assert interface.state().expandable
    assert not interface.state().expanded


def test_the_provenance_of_a_link_tells_whether_it_is_expanded(
    sheet: EntitySheet,
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN
    announced: list[QAccessible.State] = []
    monkeypatch.setattr(
        QAccessible, "updateAccessibility", lambda event: announced.append(event.changedStates())
    )
    shown(sheet, builder, scenario, scenario.dupont_services)
    button = sheet.link_rows[0].provenance_button

    # WHEN
    press(button)

    # THEN
    assert interface_of(button).state().expanded
    assert sheet.link_rows[0].provenance.isVisibleTo(sheet)
    assert [changed.expanded for changed in announced] == [True]


def test_a_role_label_has_the_width_of_the_role_column(qtbot: QtBot) -> None:
    # GIVEN
    parent = QWidget()
    qtbot.addWidget(parent)

    # WHEN
    label = RoleLabel("Directeur général", parent)

    # THEN
    assert label.width() == LINK_ROLE_WIDTH
    assert label.wordWrap()


def test_a_role_label_widens_with_its_font(qtbot: QtBot) -> None:
    # GIVEN
    parent = QWidget()
    qtbot.addWidget(parent)
    label = RoleLabel("Directeur général", parent)

    # WHEN
    label.setStyleSheet("font-size: 40px;")

    # THEN
    assert label.width() > LINK_ROLE_WIDTH
    assert label.width() >= label.fontMetrics().horizontalAdvance("Directeur")


def test_the_notes_section_shows_the_note_of_the_entity(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    NoteStore(builder.connection).save(scenario.acme, "Gérant de paille ?")

    # WHEN
    shown(sheet, builder, scenario, scenario.acme)

    # THEN
    editor = sheet.note_editor
    assert editor is not None
    assert editor.text() == "Gérant de paille ?"
    assert notes_title(sheet).accessibleName() == "Notes, 1 note"


def notes_title(sheet: EntitySheet) -> SectionTitle:
    return next(title for title in sheet.section_titles if title.title == "Notes")


def test_the_notes_section_sends_the_edited_note(
    qtbot: QtBot, sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    shown(sheet, builder, scenario, scenario.acme)
    editor = sheet.note_editor
    assert editor is not None
    editor.editor.setPlainText("Gérant de paille.")

    # WHEN
    with qtbot.waitSignal(sheet.note_edited) as edited:
        editor.flush()

    # THEN
    assert edited.args == [scenario.acme, "Gérant de paille."]


def test_a_note_saved_for_another_entity_leaves_the_notes_title_alone(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    NoteStore(builder.connection).save(scenario.acme, "Gérant de paille ?")
    shown(sheet, builder, scenario, scenario.acme)

    # WHEN
    sheet.show_saved_note(scenario.dupont_services, None)

    # THEN
    assert notes_title(sheet).accessibleName() == "Notes, 1 note"


def test_an_erased_note_empties_the_notes_title(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    NoteStore(builder.connection).save(scenario.acme, "Gérant de paille ?")
    shown(sheet, builder, scenario, scenario.acme)

    # WHEN
    sheet.show_saved_note(scenario.acme, None)

    # THEN
    assert notes_title(sheet).accessibleName() == "Notes, aucune"


def test_a_saved_note_does_not_rebuild_the_sheet(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    shown(sheet, builder, scenario, scenario.acme)
    editor = sheet.note_editor
    NoteStore(builder.connection).save(scenario.acme, "Gérant de paille ?")
    details = details_of(builder, scenario, scenario.acme)

    # WHEN
    sheet.show_details(details)

    # THEN
    assert sheet.note_editor is editor
    assert sheet.details == details


def test_leaving_an_entity_saves_its_note(
    qtbot: QtBot, sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    shown(sheet, builder, scenario, scenario.acme)
    editor = sheet.note_editor
    assert editor is not None
    editor.editor.setPlainText("À revoir.")

    # WHEN
    with qtbot.waitSignal(sheet.note_edited) as edited:
        shown(sheet, builder, scenario, scenario.dupont_services)

    # THEN
    assert edited.args == [scenario.acme, "À revoir."]
    assert sheet.note_editor is not None
    assert sheet.note_editor.text() == ""


def test_rebuilding_the_sheet_keeps_the_text_being_written(
    qtbot: QtBot, sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    shown(sheet, builder, scenario, scenario.acme)
    editor = sheet.note_editor
    assert editor is not None
    editor.editor.setPlainText("Texte en cours")
    builder.company("NOUVELLE SOCIETE", identifier="company:999999999")
    details = entity_details(builder.connection, scenario.acme, None)
    assert details is not None

    # WHEN
    with qtbot.waitSignal(sheet.note_edited):
        sheet.show_details(details)

    # THEN
    assert sheet.note_editor is not editor
    assert sheet.note_editor is not None
    assert sheet.note_editor.text() == "Texte en cours"


def shown_with_figures(
    sheet: EntitySheet, builder: InvestigationBuilder, years: tuple[FinancialYear, ...]
) -> EntityDetails:
    company = builder.company("CHAUFFAGE DES TILLEULS")
    builder.finances(company, years)
    details = entity_details(builder.connection, company, None)
    assert details is not None
    sheet.show_details(details)

    return details


def finance_texts(sheet: EntitySheet) -> list[list[str]]:
    table = sheet.finance_table
    assert table is not None

    return [[label.text() for label in table.header_labels]] + [
        [cell.text() for cell in cells] for cells in table.cells
    ]


def test_a_company_lists_its_figures_newest_year_first(
    sheet: EntitySheet, builder: InvestigationBuilder
) -> None:
    # WHEN
    shown_with_figures(
        sheet,
        builder,
        (FinancialYear(2023, 395000, None), FinancialYear(2024, 380000, -25000)),
    )

    # THEN
    assert finance_texts(sheet) == [
        ["Exercice", "Chiffre d'affaires", "Résultat net"],
        ["2024", "380\u202f000\u00a0€", "\u221225\u202f000\u00a0€"],
        ["2023", "395\u202f000\u00a0€", "Non publié"],
    ]
    titles = [title.accessibleName() for title in sheet.section_titles]
    assert "Chiffres clés, 2 exercices" in titles


def test_a_company_with_one_year_of_figures_says_so(
    sheet: EntitySheet, builder: InvestigationBuilder
) -> None:
    # WHEN
    shown_with_figures(sheet, builder, (FinancialYear(2024, 98000, 4100),))

    # THEN
    assert finance_texts(sheet)[1:] == [["2024", "98\u202f000\u00a0€", "4\u202f100\u00a0€"]]
    titles = [title.accessibleName() for title in sheet.section_titles]
    assert "Chiffres clés, 1 exercice" in titles


def test_each_figure_is_named_with_its_year(
    sheet: EntitySheet, builder: InvestigationBuilder
) -> None:
    # WHEN
    shown_with_figures(sheet, builder, (FinancialYear(2024, 380000, -25000),))

    # THEN
    table = sheet.finance_table
    assert table is not None
    [cells] = table.cells
    assert cells[1].accessibleName() == "Chiffre d'affaires 2024\u00a0: 380\u202f000\u00a0€"
    assert cells[2].accessibleName() == "Résultat net 2024\u00a0: \u221225\u202f000\u00a0€"
    assert interactive_widgets_without_accessible_name(sheet) == []


def test_the_raw_response_of_the_figures_opens_from_their_provenance(
    qtbot: QtBot, sheet: EntitySheet, builder: InvestigationBuilder
) -> None:
    # GIVEN
    details = shown_with_figures(sheet, builder, (FinancialYear(2024, 380000, -25000),))
    table = sheet.finance_table
    assert table is not None
    assert not table.provenance.isVisibleTo(sheet)
    table.provenance_button.setFocus()
    QTest.keyClick(table.provenance_button, Qt.Key.Key_Space)
    [source] = table.source_rows

    # WHEN
    with qtbot.waitSignal(sheet.raw_requested) as requested:
        QTest.keyClick(source.raw_button, Qt.Key.Key_Space)

    # THEN
    assert table.provenance_button.text() == "Provenance · 1 réponse"
    provenance_name = "Provenance des chiffres clés\u00a0: 1 réponse"
    assert table.provenance_button.accessibleName() == provenance_name
    assert details.finances is not None
    assert requested.args == [details.finances.source.response_identifier]


def test_a_company_never_read_from_the_register_shows_no_figures(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    shown(sheet, builder, scenario, scenario.dupont_services)

    # THEN
    assert sheet.finance_table is None
    assert all(title.title != "Chiffres clés" for title in sheet.section_titles)


def test_a_company_without_published_figures_says_so_with_its_source(
    sheet: EntitySheet, builder: InvestigationBuilder
) -> None:
    # WHEN
    shown_with_figures(sheet, builder, ())

    # THEN
    table = sheet.finance_table
    assert table is not None
    assert table.empty_label.text() == "Aucun chiffre publié dans le registre national."
    assert table.empty_label.isVisibleTo(sheet)
    assert table.cells == []
    assert not any(label.isVisibleTo(sheet) for label in table.header_labels)
    assert table.provenance_button.isVisibleTo(sheet)
    assert "Chiffres clés, aucun" in [title.accessibleName() for title in sheet.section_titles]


def test_a_company_with_figures_shows_no_empty_message(
    sheet: EntitySheet, builder: InvestigationBuilder
) -> None:
    # WHEN
    shown_with_figures(sheet, builder, (FinancialYear(2024, 98000, 4100),))

    # THEN
    table = sheet.finance_table
    assert table is not None
    assert not table.empty_label.isVisibleTo(sheet)
    assert all(label.isVisibleTo(sheet) for label in table.header_labels)


def frozen_acme(builder: InvestigationBuilder, scenario: PlumbersScenario) -> None:
    record = frozen_record(listed_company(90002, "ACME PLOMBERIE").record())

    assert record is not None

    FreezeDecisionStore(builder.connection).record(
        scenario.acme, record, PUBLISHED_AT, FreezeDecision.CONFIRMED
    )


def test_a_confirmed_freeze_comes_first_with_its_regime_and_its_measure(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    frozen_acme(builder, scenario)

    # WHEN
    shown(sheet, builder, scenario, scenario.acme)

    # THEN
    assert sheet.section_titles[0].title_label.text() == "GEL DES AVOIRS"
    assert sheet.badge_labels[0].text() == "Gel des avoirs"
    assert sheet.badge_labels[0].property("tone") == "badge-closed"
    [row] = sheet.freeze_rows
    assert row.text_label.text() == "Visée par une mesure de gel"
    assert row.name_label.text() == "ACME PLOMBERIE"
    assert row.regime_label.text() == "UE Régime fictif - R (UE) 2026/9000"
    assert row.measure_label.text() == (
        "Mesure (UE) 2026/9001 du 12/03/2026 · fiche 90002 du registre publié le 28/11/2026"
    )
    assert row.date_label.text().startswith("Décision prise le ")
    assert row.record_button.accessibleName() == "Fiche du registre 90002\u00a0: ACME PLOMBERIE"
    assert row.withdraw_button.accessibleName().startswith(
        "Retirer la décision\u00a0: Visée par une mesure de gel\u00a0: ACME PLOMBERIE, "
    )
    assert interactive_widgets_without_accessible_name(sheet) == []


def test_the_record_of_a_freeze_opens_on_the_site_of_the_register(
    sheet: EntitySheet,
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
    opened_urls: list[QUrl],
) -> None:
    # GIVEN
    frozen_acme(builder, scenario)
    shown(sheet, builder, scenario, scenario.acme)

    # WHEN
    sheet.freeze_rows[0].record_button.click()

    # THEN
    assert opened_urls == [
        QUrl("https://gels-avoirs.dgtresor.gouv.fr/Gels/RegistreDetail?idRegistre=90002")
    ]


def test_a_freeze_decision_is_withdrawn_with_the_keyboard(
    qtbot: QtBot, sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    frozen_acme(builder, scenario)
    shown(sheet, builder, scenario, scenario.acme)
    [row] = sheet.freeze_rows
    row.withdraw_button.setFocus()

    # WHEN
    with qtbot.waitSignal(sheet.freeze_withdrawal_requested) as withdrawal:
        QTest.keyClick(row.withdraw_button, Qt.Key.Key_Space)

    # THEN
    assert withdrawal.args == [scenario.acme, 90002, "ACME PLOMBERIE"]


def test_an_entity_without_freeze_decision_has_no_freeze_section(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # WHEN
    shown(sheet, builder, scenario, scenario.acme)

    # THEN
    assert sheet.freeze_rows == []
    assert "GEL DES AVOIRS" not in [title.title_label.text() for title in sheet.section_titles]


def test_an_association_is_named_as_such_on_its_sheet_and_in_its_references(
    sheet: EntitySheet, builder: InvestigationBuilder, scenario: PlumbersScenario
) -> None:
    # GIVEN
    builder.legal_category(scenario.acme, "9220")

    # WHEN
    shown(sheet, builder, scenario, scenario.acme)
    kind = sheet.kind_label.text()
    shown(sheet, builder, scenario, scenario.dupont_services)

    # THEN
    assert kind == "Association"
    chip = sheet.signal_cards[0].chips[0]
    assert (chip.label.text(), chip.accessibleDescription()) == ("ACME PLOMBERIE", "association")
