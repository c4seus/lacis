import sqlite3

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter
from pytestqt.qtbot import QtBot

from investigation_builder import InvestigationBuilder
from lacis.design.icons import IconFactory
from lacis.graph.descriptions import entity_summary
from lacis.graph.drawing import graph_drawing
from lacis.storage.notes import NoteStore
from lacis.tables import entity_rows
from lacis.ui.data_table import SORT_ROLE
from lacis.ui.entity_table import EntityColumn, EntityTableModel
from lacis.ui.graph_legend import NoteSwatch
from lacis.ui.graph_view import GraphScene, note_marker_area


@pytest.fixture
def builder(investigation_connection: sqlite3.Connection) -> InvestigationBuilder:
    return InvestigationBuilder(investigation_connection)


@pytest.fixture
def noted(builder: InvestigationBuilder) -> tuple[str, str]:
    acme = builder.company("ACME PLOMBERIE")
    dupont = builder.company("DUPONT SERVICES", identifier="company:222222222")
    NoteStore(builder.connection).save(acme, "Gérant de paille ?")

    return acme, dupont


def test_the_graph_knows_which_entities_have_a_note(
    builder: InvestigationBuilder, noted: tuple[str, str]
) -> None:
    # GIVEN
    acme, dupont = noted

    # WHEN
    drawing = graph_drawing(builder.connection)

    # THEN
    assert drawing.require_node(acme).noted
    assert not drawing.require_node(dupont).noted
    assert entity_summary(drawing, drawing.require_node(acme)).endswith(", avec une note")
    assert "note" not in entity_summary(drawing, drawing.require_node(dupont))


def test_a_noted_entity_carries_its_marker_in_the_graph(
    builder: InvestigationBuilder, icon_factory: IconFactory, noted: tuple[str, str]
) -> None:
    # GIVEN
    acme, _ = noted
    scene = GraphScene(icon_factory.colours_provider)
    drawing = graph_drawing(builder.connection)

    # WHEN
    scene.show_drawing(drawing)

    # THEN
    item = scene.node_items[acme]
    assert item.boundingRect().contains(note_marker_area(item.node))
    assert "avec une note" in item.toolTip()


def blank_image() -> QImage:
    image = QImage(400, 400, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)

    return image


def test_a_noted_entity_is_painted_with_its_marker(
    builder: InvestigationBuilder, icon_factory: IconFactory, noted: tuple[str, str]
) -> None:
    # GIVEN
    scene = GraphScene(icon_factory.colours_provider)
    scene.show_drawing(graph_drawing(builder.connection))
    image = blank_image()
    painter = QPainter(image)

    # WHEN
    scene.render(painter)
    painter.end()

    # THEN
    assert image != blank_image()


def test_the_entity_rows_know_which_entities_have_a_note(
    builder: InvestigationBuilder, noted: tuple[str, str]
) -> None:
    # GIVEN
    acme, dupont = noted

    # WHEN
    rows = tuple(entity_rows(builder.connection, None))

    # THEN
    assert {row.identifier: row.noted for row in rows} == {acme: True, dupont: False}


def test_the_entities_table_shows_which_entities_have_a_note(
    builder: InvestigationBuilder, icon_factory: IconFactory, noted: tuple[str, str]
) -> None:
    # GIVEN
    rows = tuple(entity_rows(builder.connection, None))
    model = EntityTableModel(icon_factory.colours_provider)

    # WHEN
    model.show_rows(rows)

    # THEN
    cells = [model.index(index, EntityColumn.NOTE) for index in range(len(rows))]
    assert [cell.data() for cell in cells] == ["Oui", ""]
    assert [cell.data(Qt.ItemDataRole.AccessibleTextRole) for cell in cells] == [
        "avec une note",
        "sans note",
    ]
    assert [cell.data(SORT_ROLE) for cell in cells] == [1.0, 0.0]


def test_the_legend_draws_the_note_marker(qtbot: QtBot, icon_factory: IconFactory) -> None:
    # GIVEN
    swatch = NoteSwatch(icon_factory.colours_provider)
    qtbot.addWidget(swatch)

    # WHEN
    picture = swatch.grab()

    # THEN
    assert not picture.isNull()
