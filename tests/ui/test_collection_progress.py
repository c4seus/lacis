from dataclasses import replace
from datetime import date

import pytest
from PySide6.QtGui import QAccessible
from PySide6.QtWidgets import QWidget
from pytestqt.qtbot import QtBot

from investigation_builder import InvestigationBuilder
from lacis.design.icons import IconFactory
from lacis.graph.background import investigation_lock
from lacis.graph.progress import ExpansionProgress
from lacis.review import ReviewNews, RunningCollection
from lacis.storage.entities import EntityKind
from lacis.storage.investigations import InvestigationLibrary
from lacis.ui import announcements
from lacis.ui.collection_progress import CollectionProgressPanel
from lacis.ui.investigation_columns import OVERLAY_MARGIN, GraphArea
from lacis.ui.main_window import MainWindow
from lacis.ui.news_announcer import GROUPING_MILLISECONDS
from sample_investigation import INVESTIGATION_NAME

WAIT_MILLISECONDS = 10_000
ACME = RunningCollection("company:111111111", "Extension de ACME PLOMBERIE")
NOTICES = RunningCollection("company:222222222", "Rafraîchissement des annonces de DUPONT")

type Heard = list[tuple[str, QAccessible.AnnouncementPoliteness]]


@pytest.fixture
def panel(qtbot: QtBot) -> CollectionProgressPanel:
    panel = CollectionProgressPanel()
    qtbot.addWidget(panel)

    return panel


def test_each_running_collection_shows_its_progress_and_a_cancel_button(
    panel: CollectionProgressPanel,
) -> None:
    # WHEN
    panel.show_collections((ACME, NOTICES))

    # THEN
    assert panel.isVisibleTo(panel)
    assert panel.accessibleName() == "Collectes en cours"
    row = panel.rows[ACME.identifier]
    assert row.title_label.text() == "Extension de ACME PLOMBERIE"
    assert row.status_label.text() == "Démarrage…"
    assert row.bar.maximum() == 0
    assert row.bar.accessibleName() == "Extension de ACME PLOMBERIE"
    assert row.cancel_button.text() == "Annuler"
    assert row.cancel_button.accessibleName() == "Annuler\u00a0: Extension de ACME PLOMBERIE"


def test_a_new_panel_is_hidden(qtbot: QtBot) -> None:
    # WHEN
    panel = CollectionProgressPanel()
    qtbot.addWidget(panel)

    # THEN
    assert not panel.isVisibleTo(panel)


def test_a_collection_that_progresses_keeps_its_row(panel: CollectionProgressPanel) -> None:
    # GIVEN
    panel.show_collections((ACME, NOTICES))
    row = panel.rows[ACME.identifier]

    # WHEN
    panel.show_collections((replace(ACME, progress=ExpansionProgress(4, 2)), NOTICES))

    # THEN
    assert panel.rows[ACME.identifier] is row
    assert row.status_label.text() == "4 requêtes, 2 nouvelles entités"
    assert row.bar.accessibleDescription() == "4 requêtes, 2 nouvelles entités"


def test_the_cancel_button_asks_to_cancel_its_collection(
    qtbot: QtBot, panel: CollectionProgressPanel
) -> None:
    # GIVEN
    panel.show_collections((ACME,))
    row = panel.rows[ACME.identifier]

    # WHEN
    with qtbot.waitSignal(panel.cancel_requested) as requested:
        row.cancel_button.click()

    # THEN
    assert requested.args == [ACME.identifier]


def test_the_cancel_button_waits_while_its_collection_stops(
    panel: CollectionProgressPanel,
) -> None:
    # GIVEN
    panel.show_collections((ACME,))
    row = panel.rows[ACME.identifier]

    # WHEN
    panel.show_collections((replace(ACME, cancelling=True),))

    # THEN
    assert not row.cancel_button.isEnabled()
    assert row.status_label.text() == "Annulation en cours…"


def test_a_finished_collection_leaves_the_panel(panel: CollectionProgressPanel) -> None:
    # GIVEN
    panel.show_collections((ACME, NOTICES))

    # WHEN
    panel.show_collections((NOTICES,))

    # THEN
    assert list(panel.rows) == [NOTICES.identifier]


def test_the_panel_hides_once_nothing_runs(panel: CollectionProgressPanel) -> None:
    # GIVEN
    panel.show_collections((ACME, NOTICES))

    # WHEN
    panel.show_collections(())

    # THEN
    assert panel.rows == {}
    assert not panel.isVisibleTo(panel)


def test_the_panel_sits_at_the_top_right_of_the_graph(
    qtbot: QtBot, icon_factory: IconFactory
) -> None:
    # GIVEN
    area = GraphArea(icon_factory)
    qtbot.addWidget(area)
    area.resize(900, 600)
    area.show()
    area.show_collections((ACME,))

    # WHEN
    area.show_collections((ACME, NOTICES))
    area.grab()

    # THEN
    panel = area.progress_panel
    assert all(row.isVisibleTo(panel) for row in panel.rows.values())
    assert panel.height() == panel.rows_layout.totalHeightForWidth(panel.width())
    assert panel.isVisible()
    assert panel.geometry().right() == area.width() - OVERLAY_MARGIN - 1
    assert panel.y() == OVERLAY_MARGIN
    row = panel.rows[ACME.identifier]
    assert row.geometry().bottom() < panel.height()
    assert row.status_label.height() >= row.status_label.sizeHint().height()


@pytest.fixture
def library(library: InvestigationLibrary) -> InvestigationLibrary:
    with library.open(INVESTIGATION_NAME) as opened:
        builder = InvestigationBuilder(opened.connection)
        builder.mandate(
            builder.person("Jean", "DUPONT"),
            builder.company("SOCIETE", date(2024, 5, 2), identifier="company:111111111"),
        )

    return library


@pytest.fixture
def heard(monkeypatch: pytest.MonkeyPatch) -> Heard:
    messages: Heard = []

    def record(
        widget: QWidget,
        message: str,
        politeness: QAccessible.AnnouncementPoliteness = announcements.ASSERTIVE,
    ) -> None:
        messages.append((message, politeness))

    monkeypatch.setattr(announcements, "announce", record)

    return messages


def select_company(window: MainWindow) -> str:
    page = window.investigation_page
    company = next(
        node.identifier
        for node in page.graph_view.drawing.nodes
        if node.kind is EntityKind.COMPANY
    )
    page.show_entity(company, "")

    return company


def test_an_expansion_shows_its_progress_and_is_announced_at_start(
    qtbot: QtBot, window: MainWindow, heard: Heard
) -> None:
    # GIVEN
    select_company(window)
    panel = window.investigation_page.graph_area.progress_panel
    heard.clear()

    # WHEN
    window.main_menu_bar.expand_action.trigger()

    # THEN
    assert panel.isVisible()
    assert heard[0] == ("Extension de SOCIETE en cours…", announcements.POLITE)
    qtbot.waitUntil(lambda: not window.review_actions.expansions, timeout=WAIT_MILLISECONDS)


def test_a_finished_expansion_hides_its_progress_and_is_announced(
    qtbot: QtBot, window: MainWindow, heard: Heard
) -> None:
    # GIVEN
    select_company(window)
    panel = window.investigation_page.graph_area.progress_panel
    heard.clear()

    # WHEN
    window.main_menu_bar.expand_action.trigger()
    qtbot.waitUntil(lambda: not window.review_actions.expansions, timeout=WAIT_MILLISECONDS)

    # THEN
    assert not panel.isVisible()
    message, politeness = heard[-1]
    assert message.startswith("Extension de SOCIETE terminée\u00a0: ")
    assert politeness == announcements.POLITE


def test_an_expansion_is_cancelled_from_its_progress(
    qtbot: QtBot, window: MainWindow, library: InvestigationLibrary, heard: Heard
) -> None:
    # GIVEN
    company = select_company(window)
    panel = window.investigation_page.graph_area.progress_panel
    lock = investigation_lock(window.collection_settings(INVESTIGATION_NAME))
    lock.acquire()
    window.main_menu_bar.expand_action.trigger()
    row = panel.rows[company]

    # WHEN
    try:
        with qtbot.waitSignal(window.review_actions.changed, timeout=WAIT_MILLISECONDS):
            row.cancel_button.click()
    finally:
        lock.release()

    # THEN
    assert not panel.isVisible()
    assert window.main_menu_bar.expand_action.isEnabled()
    assert heard[-1] == (
        "Extension de SOCIETE annulée\u00a0: rien n'a été ajouté",
        announcements.POLITE,
    )
    assert window.notification_area.notifications[-1].message == heard[-1][0]


def test_what_an_expansion_adds_to_examine_is_announced_politely_once(
    qtbot: QtBot, window: MainWindow, heard: Heard
) -> None:
    # GIVEN
    select_company(window)
    heard.clear()

    # WHEN
    window.main_menu_bar.expand_action.trigger()
    qtbot.waitUntil(lambda: not window.review_actions.expansions, timeout=WAIT_MILLISECONDS)
    qtbot.waitUntil(
        lambda: any(message.startswith("À examiner\u00a0: ") for message, _ in heard),
        timeout=WAIT_MILLISECONDS,
    )

    # THEN
    news = [heard_item for heard_item in heard if heard_item[0].startswith("À examiner\u00a0: ")]
    assert news == [("À examiner\u00a0: 1 nouvel homonyme à vérifier.", announcements.POLITE)]


def test_closing_the_investigation_forgets_the_news(
    qtbot: QtBot, window: MainWindow, heard: Heard
) -> None:
    # GIVEN
    window.news.add(ReviewNews(homonyms=frozenset({("person:1", "person:2")})))

    # WHEN
    window.show_home()
    qtbot.wait(GROUPING_MILLISECONDS + 100)

    # THEN
    assert heard == []
    assert window.previous_overview is None
