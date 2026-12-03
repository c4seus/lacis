import sqlite3
from datetime import date

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter
from pytestqt.qtbot import QtBot

from investigation_builder import InvestigationBuilder
from lacis.design.icons import IconFactory
from lacis.graph.descriptions import entity_summary
from lacis.graph.drawing import graph_drawing
from lacis.graph.filters import GraphFilter
from lacis.storage.investigations import InvestigationLibrary
from lacis.storage.tags import TagStore
from lacis.storage.verdicts import Verdict, VerdictStore
from lacis.tables import entity_rows
from lacis.ui.data_table import SORT_ROLE
from lacis.ui.entity_table import EntityColumn, EntityTableModel
from lacis.ui.graph_legend import VerdictSwatch
from lacis.ui.graph_view import GraphScene, verdict_badge_area
from lacis.ui.main_window import MainWindow
from main_windows import clear_filter_button
from sample_investigation import INVESTIGATION_NAME

ACME = "company:111111111"
DUPONT = "company:222222222"


@pytest.fixture
def builder(investigation_connection: sqlite3.Connection) -> InvestigationBuilder:
    builder = InvestigationBuilder(investigation_connection)
    builder.company("ACME PLOMBERIE", identifier=ACME)
    builder.company("DUPONT SERVICES", identifier=DUPONT)
    VerdictStore(builder.connection).save(ACME, Verdict.SUSPECT, "")

    return builder


def test_the_graph_knows_the_verdict_of_each_entity(builder: InvestigationBuilder) -> None:
    # WHEN
    drawing = graph_drawing(builder.connection)

    # THEN
    acme = drawing.require_node(ACME)
    assert acme.verdict is Verdict.SUSPECT
    assert drawing.require_node(DUPONT).verdict is None
    assert "verdict\u00a0: suspect" in entity_summary(drawing, acme)


def test_the_verdict_badge_sits_on_its_entity(
    builder: InvestigationBuilder, icon_factory: IconFactory
) -> None:
    # GIVEN
    drawing = graph_drawing(builder.connection)
    scene = GraphScene(icon_factory.colours_provider)

    # WHEN
    scene.show_drawing(drawing)

    # THEN
    assert (
        scene.node_items[ACME]
        .boundingRect()
        .contains(verdict_badge_area(drawing.require_node(ACME)))
    )


def blank_image() -> QImage:
    image = QImage(400, 400, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)

    return image


def test_the_graph_paints_the_verdict_of_each_entity(
    builder: InvestigationBuilder, icon_factory: IconFactory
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


@pytest.mark.parametrize("verdict", list(Verdict))
def test_the_legend_draws_each_verdict(
    qtbot: QtBot, icon_factory: IconFactory, verdict: Verdict
) -> None:
    # GIVEN
    swatch = VerdictSwatch(verdict, icon_factory.colours_provider)
    qtbot.addWidget(swatch)

    # WHEN
    picture = swatch.grab()

    # THEN
    assert not picture.isNull()


@pytest.mark.parametrize("verdict", list(Verdict))
def test_the_graph_filter_keeps_the_entities_of_a_verdict(
    builder: InvestigationBuilder, verdict: Verdict
) -> None:
    # GIVEN
    VerdictStore(builder.connection).save(DUPONT, verdict, "")
    drawing = graph_drawing(builder.connection)
    graph_filter = GraphFilter().showing_verdict(verdict)

    # WHEN
    shown = graph_filter.shown_identifiers(drawing)

    # THEN
    assert shown == {DUPONT} | ({ACME} if verdict is Verdict.SUSPECT else set())
    assert graph_filter.is_active


def test_the_entities_table_shows_and_sorts_the_verdict(
    builder: InvestigationBuilder, icon_factory: IconFactory
) -> None:
    # GIVEN
    rows = tuple(entity_rows(builder.connection, None))
    model = EntityTableModel(icon_factory.colours_provider)

    # WHEN
    model.show_rows(rows)

    # THEN
    spoken = Qt.ItemDataRole.AccessibleTextRole
    cells = {
        row.identifier: model.index(index, EntityColumn.VERDICT) for index, row in enumerate(rows)
    }
    assert cells[ACME].data() == "Suspect"
    assert cells[DUPONT].data() == ""
    assert cells[ACME].data(spoken) == "verdict Suspect"
    assert cells[DUPONT].data(spoken) == "sans verdict"
    assert cells[ACME].data(SORT_ROLE) == 1.0
    assert cells[DUPONT].data(SORT_ROLE) == -1.0


@pytest.fixture
def library(library: InvestigationLibrary) -> InvestigationLibrary:
    with library.open(INVESTIGATION_NAME) as opened:
        builder = InvestigationBuilder(opened.connection)
        builder.company("ACME PLOMBERIE", date(2021, 3, 1), identifier=ACME)
        builder.company("DUPONT SERVICES", date(2019, 4, 2), identifier=DUPONT)
        VerdictStore(opened.connection).save(ACME, Verdict.SUSPECT, "")
        VerdictStore(opened.connection).save(DUPONT, Verdict.DISMISSED, "")
        TagStore(opened.connection).add(ACME, "Client")
        TagStore(opened.connection).add(DUPONT, "Client")

    return library


def shown_everywhere(window: MainWindow) -> tuple[list[str], list[str], list[str]]:
    page = window.investigation_page
    graph = sorted(page.graph_area.filter_chip.graph_filter.shown_identifiers(page.drawing))
    queue = [row.entity.identifier for row in page.queue_column.review_list.rows]
    table = sorted(page.details_panel.entities_tab.shown_identifiers())

    return graph, queue, table


def test_the_graph_menu_offers_every_verdict(window: MainWindow) -> None:
    # WHEN
    chip = window.investigation_page.graph_area.filter_chip

    # THEN
    assert [action.text() for action in chip.verdict_menu.actions()] == [
        "Tous les verdicts",
        "À vérifier",
        "Suspect",
        "Écarté",
        "Confirmé",
    ]


def test_the_graph_menu_filters_every_view_by_verdict(window: MainWindow) -> None:
    # GIVEN
    page = window.investigation_page

    # WHEN
    page.graph_area.filter_chip.verdict_actions[Verdict.SUSPECT].trigger()

    # THEN
    assert page.verdict is Verdict.SUSPECT
    assert shown_everywhere(window) == ([ACME], [ACME], [ACME])
    assert page.details_panel.entities_tab.verdict_box.currentText() == "Suspect"


def test_the_entities_tab_filters_every_view_by_verdict(window: MainWindow) -> None:
    # GIVEN
    page = window.investigation_page
    box = page.details_panel.entities_tab.verdict_box

    # WHEN
    box.setCurrentIndex(box.findData(Verdict.DISMISSED.value))

    # THEN
    assert page.verdict is Verdict.DISMISSED
    assert shown_everywhere(window) == ([DUPONT], [DUPONT], [DUPONT])
    assert page.graph_area.filter_chip.verdict_actions[Verdict.DISMISSED].isChecked()


def test_a_tag_and_a_verdict_filter_together(window: MainWindow) -> None:
    # GIVEN
    page = window.investigation_page
    page.filter_entities("client", page.verdict)

    # WHEN
    page.filter_entities("client", Verdict.SUSPECT)

    # THEN
    review_list = page.queue_column.review_list
    assert review_list.entity_filter is not None
    assert review_list.entity_filter.description == "Tag\u00a0: Client · Verdict\u00a0: Suspect"
    assert shown_everywhere(window) == ([ACME], [ACME], [ACME])


def test_a_tag_and_a_verdict_clear_together(window: MainWindow) -> None:
    # GIVEN
    page = window.investigation_page
    page.filter_entities("client", Verdict.SUSPECT)
    button = clear_filter_button(window)
    assert button is not None

    # WHEN
    button.click()

    # THEN
    assert (page.tag, page.verdict) == (None, None)
    assert shown_everywhere(window) == ([ACME, DUPONT], [ACME, DUPONT], [ACME, DUPONT])
    assert page.details_panel.entities_tab.verdict_box.currentText() == "Tous les verdicts"
    assert page.graph_area.filter_chip.verdict_actions[None].isChecked()


def test_showing_everything_in_the_graph_clears_the_verdict(window: MainWindow) -> None:
    # GIVEN
    page = window.investigation_page
    page.filter_entities(None, Verdict.SUSPECT)

    # WHEN
    page.graph_area.filter_chip.show_everything()

    # THEN
    assert page.verdict is None
    assert page.queue_column.review_list.entity_filter is None


def test_a_verdict_never_hides_a_fact_or_a_signal(window: MainWindow) -> None:
    # WHEN
    page = window.investigation_page

    # THEN
    assert len(page.drawing.nodes) == 2
    assert page.graph_area.filter_chip.text() == "Filtres · tous les types"
