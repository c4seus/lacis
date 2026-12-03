import sqlite3
from collections.abc import Iterable
from dataclasses import replace

import pytest
from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from graph_scenario import PlumbersScenario, phoenix_report, plumbers_scenario
from investigation_builder import InvestigationBuilder
from lacis.design.icons import IconFactory
from lacis.graph.drawing import GraphDrawing, graph_drawing
from lacis.graph.filters import GraphFilter
from lacis.storage.entities import EntityKind
from lacis.ui.data_table import IDENTIFIER_ROLE
from lacis.ui.graph_list import (
    LIST_ACCESSIBLE_NAME,
    GraphList,
    entity_key,
    is_entity,
    kind_key,
    link_key,
)

ENTITY_ROWS = (
    "Entreprises (3)",
    "  ACME PLOMBERIE",
    "  DUPONT SERVICES",
    "  HOLDING DUPONT",
    "Personnes (2)",
    "  Jean DUPONT (1980-05)",
    "  Jean Pierre DUPONT (1980-05)",
    "Adresses (1)",
    "  12 RUE DES LILAS 31000 TOULOUSE",
    "Établissements (2)",
    "  Siège — TOULOUSE",
    "  Siège — TOULOUSE",
    "Entreprises étrangères (1)",
    "  DUPONT INVEST LTD",
)


@pytest.fixture
def scenario(investigation_connection: sqlite3.Connection) -> PlumbersScenario:
    return plumbers_scenario(InvestigationBuilder(investigation_connection))


@pytest.fixture
def drawing(
    investigation_connection: sqlite3.Connection, scenario: PlumbersScenario
) -> GraphDrawing:
    return graph_drawing(investigation_connection, phoenix_report(scenario))


@pytest.fixture
def graph_list(qtbot: QtBot, icon_factory: IconFactory, drawing: GraphDrawing) -> GraphList:
    graph_list = GraphList(icon_factory.colours_provider)
    qtbot.addWidget(graph_list)
    graph_list.resize(500, 700)
    graph_list.show()
    qtbot.waitExposed(graph_list)
    graph_list.show_drawing(drawing)

    return graph_list


def shown_rows(graph_list: GraphList) -> list[str]:
    rows = []
    index = graph_list.model().index(0, 0)

    while index.isValid():
        depth = 0
        parent = index.parent()

        while parent.isValid():
            depth += 1
            parent = parent.parent()
        rows.append(f"{'  ' * depth}{index.data()}")
        index = graph_list.indexBelow(index)

    return rows


def index_of(graph_list: GraphList, key: str) -> QModelIndex:
    return graph_list.list_model.index_of(key)


def first_child(index: QModelIndex) -> QModelIndex:
    return index.model().index(0, 0, index)


def spoken(graph_list: GraphList, key: str) -> str:
    return str(index_of(graph_list, key).data(Qt.ItemDataRole.AccessibleTextRole))


def press(graph_list: GraphList, key: Qt.Key) -> None:
    QTest.keyClick(graph_list, key)


def test_the_list_groups_the_entities_by_kind_with_their_links_folded(
    graph_list: GraphList,
) -> None:
    # WHEN
    rows = shown_rows(graph_list)

    # THEN
    assert rows == list(ENTITY_ROWS)
    assert graph_list.accessibleName() == LIST_ACCESSIBLE_NAME
    assert graph_list.isHeaderHidden()


def test_every_entity_and_every_link_is_in_the_list(
    graph_list: GraphList, drawing: GraphDrawing
) -> None:
    # WHEN
    graph_list.expandAll()

    # THEN
    keys = graph_list.list_model.items

    for node in drawing.nodes:
        assert entity_key(node.identifier) in keys

    for edge in drawing.edges:
        assert link_key(edge.source, edge.identifier) in keys
        assert link_key(edge.target, edge.identifier) in keys
    assert len(shown_rows(graph_list)) == len(ENTITY_ROWS) + 2 * len(drawing.edges)


def test_a_group_is_spoken_with_its_number_of_entities(graph_list: GraphList) -> None:
    # WHEN
    text = spoken(graph_list, kind_key(EntityKind.COMPANY))

    # THEN
    assert text == "Entreprises, 3 entités"


def test_an_entity_is_spoken_with_its_kind_and_its_number_of_links(
    graph_list: GraphList, scenario: PlumbersScenario
) -> None:
    # WHEN
    text = spoken(graph_list, entity_key(scenario.holding))

    # THEN
    assert text == "HOLDING DUPONT, entreprise, connue comme dirigeante seulement, 1 lien"


def test_a_link_is_spoken_and_leads_to_the_other_entity(
    graph_list: GraphList, scenario: PlumbersScenario
) -> None:
    # WHEN
    link = first_child(index_of(graph_list, entity_key(scenario.holding)))

    # THEN
    assert link.data(Qt.ItemDataRole.AccessibleTextRole) == "Directeur général de ACME PLOMBERIE"
    assert link.data(Qt.ItemDataRole.ToolTipRole) == "Directeur général de ACME PLOMBERIE"
    assert link.data(IDENTIFIER_ROLE) == scenario.acme


def test_only_the_rows_of_the_entities_are_entities(
    graph_list: GraphList, scenario: PlumbersScenario
) -> None:
    # GIVEN
    holding = index_of(graph_list, entity_key(scenario.holding))

    # WHEN
    found = [is_entity(index) for index in (holding, first_child(holding), QModelIndex())]

    # THEN
    assert found == [True, False, False]


def test_each_row_shows_the_icon_of_the_kind_it_leads_to(
    graph_list: GraphList, scenario: PlumbersScenario
) -> None:
    # GIVEN
    group = index_of(graph_list, kind_key(EntityKind.PERSON))
    link = first_child(index_of(graph_list, entity_key(scenario.holding)))

    # WHEN
    icons = [index.data(Qt.ItemDataRole.DecorationRole) for index in (group, link)]

    # THEN
    kind_icons = graph_list.list_model.kind_icons
    assert [icon.cacheKey() for icon in icons] == [
        kind_icons.icon(EntityKind.PERSON).cacheKey(),
        kind_icons.icon(EntityKind.COMPANY).cacheKey(),
    ]


def test_the_list_describes_the_graph(graph_list: GraphList) -> None:
    # WHEN
    description = graph_list.accessibleDescription()

    # THEN
    assert description == "9 entités, 9 liens, 4 entités signalées"


def test_the_list_describes_its_filter(graph_list: GraphList) -> None:
    # WHEN
    graph_list.apply_filter(GraphFilter(flagged_only=True))

    # THEN
    assert graph_list.accessibleDescription() == (
        "9 entités, 9 liens, 4 entités signalées, 5 entités masquées"
    )


def test_the_list_follows_the_filters_of_the_graph(graph_list: GraphList) -> None:
    # WHEN
    graph_list.apply_filter(GraphFilter(flagged_only=True))

    # THEN
    assert shown_rows(graph_list) == [
        "Entreprises (2)",
        "  ACME PLOMBERIE",
        "  DUPONT SERVICES",
        "Personnes (2)",
        "  Jean DUPONT (1980-05)",
        "  Jean Pierre DUPONT (1980-05)",
    ]


def test_the_right_arrow_opens_the_links_of_an_entity(
    graph_list: GraphList, scenario: PlumbersScenario
) -> None:
    # GIVEN
    walk_from_the_holding(graph_list, scenario, [Qt.Key.Key_Right])

    # WHEN
    press(graph_list, Qt.Key.Key_Down)

    # THEN
    assert graph_list.currentIndex().data() == "Directeur général de ACME PLOMBERIE"


def walk_from_the_holding(
    graph_list: GraphList, scenario: PlumbersScenario, keys: Iterable[Qt.Key]
) -> None:
    graph_list.setFocus()
    graph_list.setCurrentIndex(index_of(graph_list, entity_key(scenario.holding)))

    for key in keys:
        press(graph_list, key)


def test_the_down_arrow_goes_from_the_last_link_to_the_next_group(
    graph_list: GraphList, scenario: PlumbersScenario
) -> None:
    # GIVEN
    walk_from_the_holding(graph_list, scenario, [Qt.Key.Key_Right, Qt.Key.Key_Down])

    # WHEN
    press(graph_list, Qt.Key.Key_Down)

    # THEN
    assert graph_list.currentIndex().data() == "Personnes (2)"


def test_the_down_arrow_goes_from_a_group_to_its_first_entity(
    graph_list: GraphList, scenario: PlumbersScenario
) -> None:
    # GIVEN
    walk_from_the_holding(
        graph_list, scenario, [Qt.Key.Key_Right, Qt.Key.Key_Down, Qt.Key.Key_Down]
    )

    # WHEN
    press(graph_list, Qt.Key.Key_Down)

    # THEN
    assert graph_list.currentIndex().data(IDENTIFIER_ROLE) == scenario.jean


def test_moving_to_a_group_chooses_nothing(graph_list: GraphList) -> None:
    # GIVEN
    chosen = chosen_entities(graph_list)
    graph_list.setFocus()

    # WHEN
    graph_list.setCurrentIndex(index_of(graph_list, kind_key(EntityKind.COMPANY)))

    # THEN
    assert chosen == []


def chosen_entities(graph_list: GraphList) -> list[str]:
    chosen: list[str] = []
    graph_list.entity_chosen.connect(chosen.append)

    return chosen


def test_moving_to_an_entity_chooses_it(graph_list: GraphList, scenario: PlumbersScenario) -> None:
    # GIVEN
    chosen = chosen_entities(graph_list)
    graph_list.setFocus()
    graph_list.setCurrentIndex(index_of(graph_list, kind_key(EntityKind.COMPANY)))

    # WHEN
    press(graph_list, Qt.Key.Key_Down)

    # THEN
    assert chosen == [scenario.acme]


def test_moving_to_a_link_chooses_nothing(graph_list: GraphList) -> None:
    # GIVEN
    chosen = chosen_entities(graph_list)
    graph_list.setFocus()
    graph_list.setCurrentIndex(index_of(graph_list, kind_key(EntityKind.COMPANY)))
    press(graph_list, Qt.Key.Key_Down)
    graph_list.expand(graph_list.currentIndex())
    chosen.clear()

    # WHEN
    press(graph_list, Qt.Key.Key_Down)

    # THEN
    assert chosen == []


def test_activating_a_link_chooses_the_entity_it_leads_to(
    graph_list: GraphList, scenario: PlumbersScenario
) -> None:
    # GIVEN
    chosen = chosen_entities(graph_list)
    holding = index_of(graph_list, entity_key(scenario.holding))
    graph_list.expand(holding)
    graph_list.setFocus()
    graph_list.setCurrentIndex(first_child(holding))
    chosen.clear()

    # WHEN
    press(graph_list, Qt.Key.Key_Return)

    # THEN
    assert chosen == [scenario.acme]


def test_activating_a_group_chooses_nothing(graph_list: GraphList) -> None:
    # GIVEN
    chosen = chosen_entities(graph_list)

    # WHEN
    graph_list.activated.emit(index_of(graph_list, kind_key(EntityKind.COMPANY)))

    # THEN
    assert chosen == []


def test_an_entity_chosen_elsewhere_is_selected_in_the_list(
    graph_list: GraphList, scenario: PlumbersScenario
) -> None:
    # GIVEN
    chosen = chosen_entities(graph_list)
    graph_list.collapse(index_of(graph_list, kind_key(EntityKind.ADDRESS)))

    # WHEN
    graph_list.mark_selected(scenario.address)

    # THEN
    assert graph_list.currentIndex() == index_of(graph_list, entity_key(scenario.address))
    assert graph_list.selected_identifier() == scenario.address
    assert graph_list.isExpanded(index_of(graph_list, kind_key(EntityKind.ADDRESS)))
    assert chosen == []


def test_marking_the_selected_entity_again_chooses_nothing(
    graph_list: GraphList, scenario: PlumbersScenario
) -> None:
    # GIVEN
    chosen = chosen_entities(graph_list)
    graph_list.mark_selected(scenario.address)

    # WHEN
    graph_list.mark_selected(scenario.address)

    # THEN
    assert graph_list.selected_identifier() == scenario.address
    assert chosen == []


def test_marking_no_entity_clears_the_selection(
    graph_list: GraphList, scenario: PlumbersScenario
) -> None:
    # GIVEN
    graph_list.mark_selected(scenario.address)

    # WHEN
    graph_list.mark_selected(None)

    # THEN
    assert graph_list.selected_identifier() is None


@pytest.mark.parametrize("selected", [None, "address"])
def test_marking_an_entity_missing_from_the_list_keeps_the_selection(
    graph_list: GraphList, scenario: PlumbersScenario, selected: str | None
) -> None:
    # GIVEN
    identifier = None if selected is None else getattr(scenario, selected)
    graph_list.mark_selected(identifier)

    # WHEN
    graph_list.mark_selected("company:999999999")

    # THEN
    assert graph_list.selected_identifier() == identifier


def test_a_new_drawing_keeps_the_folds_and_the_current_row(
    graph_list: GraphList, drawing: GraphDrawing, scenario: PlumbersScenario
) -> None:
    # GIVEN
    graph_list.collapse(index_of(graph_list, kind_key(EntityKind.ADDRESS)))
    graph_list.expand(index_of(graph_list, entity_key(scenario.holding)))
    graph_list.expand(index_of(graph_list, entity_key(scenario.jean)))
    graph_list.collapse(index_of(graph_list, entity_key(scenario.jean)))
    graph_list.setCurrentIndex(first_child(index_of(graph_list, entity_key(scenario.holding))))
    chosen = chosen_entities(graph_list)
    kept = tuple(edge for edge in drawing.edges if not edge.touches(scenario.invest))

    # WHEN
    graph_list.show_drawing(replace(drawing, edges=kept))

    # THEN
    assert spoken(graph_list, entity_key(scenario.invest)) == (
        "DUPONT INVEST LTD, entreprise étrangère, 0 lien"
    )
    assert not graph_list.isExpanded(index_of(graph_list, kind_key(EntityKind.ADDRESS)))
    assert graph_list.isExpanded(index_of(graph_list, kind_key(EntityKind.PERSON)))
    assert graph_list.isExpanded(index_of(graph_list, entity_key(scenario.holding)))
    assert not graph_list.isExpanded(index_of(graph_list, entity_key(scenario.jean)))
    assert graph_list.currentIndex().data() == "Directeur général de ACME PLOMBERIE"
    assert chosen == []


def test_an_unchanged_drawing_leaves_the_list_alone(
    graph_list: GraphList, drawing: GraphDrawing
) -> None:
    # GIVEN
    items = graph_list.list_model.items

    # WHEN
    graph_list.show_drawing(replace(drawing))

    # THEN
    assert graph_list.list_model.items is items


def test_an_empty_graph_empties_the_list(graph_list: GraphList) -> None:
    # WHEN
    graph_list.show_drawing(GraphDrawing())

    # THEN
    assert shown_rows(graph_list) == []
    assert graph_list.accessibleDescription() == "Graphe vide"
