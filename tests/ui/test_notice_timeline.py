import sqlite3
from dataclasses import replace
from datetime import UTC, date, datetime

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QAccessible
from pytestqt.qtbot import QtBot

from accessibility_checks import interface_of
from graph_scenario import PlumbersScenario, plumbers_scenario
from investigation_builder import COURT, InvestigationBuilder
from lacis.design.icons import IconFactory
from lacis.details import NoticeLine, entity_details
from lacis.storage.notices import NoticeFamily, NoticeRole
from lacis.ui.entity_sheet import EntitySheet
from lacis.ui.notice_timeline import NoticeTimeline

REMOVAL = NoticeLine(
    "A202300000001",
    NoticeFamily.REMOVAL,
    date(2023, 1, 20),
    "Radiation du registre du commerce et des sociétés",
    COURT,
    "",
    4,
    NoticeRole.SUBJECT,
)
SALE = NoticeLine(
    "A202200000002",
    NoticeFamily.SALE,
    date(2022, 3, 1),
    "Vente du fonds",
    COURT,
    "",
    5,
    NoticeRole.PREVIOUS_OWNER,
    datetime(2026, 11, 12, 10, 0, tzinfo=UTC),
)
CLOSING = NoticeLine(
    "A202200000003",
    NoticeFamily.INSOLVENCY,
    date(2022, 12, 5),
    "Clôture pour insuffisance d'actif",
    COURT,
    "Jugement du 28/11/2022",
    6,
    NoticeRole.SUBJECT,
)


@pytest.fixture
def timeline(qtbot: QtBot, icon_factory: IconFactory) -> NoticeTimeline:
    timeline = NoticeTimeline((REMOVAL, CLOSING, SALE), icon_factory.colours_provider)
    qtbot.addWidget(timeline)
    timeline.resize(400, 600)
    timeline.show()
    return timeline


def test_each_notice_shows_its_date_family_summary_and_court(timeline: NoticeTimeline) -> None:
    removal, closing, sale = timeline.items
    assert removal.date_label.text() == "20/01/2023"
    assert removal.family_badge.text() == "Radiation"
    assert removal.family_badge.property("tone") == "badge-high"
    assert removal.summary_label.text() == REMOVAL.summary
    assert removal.court_label.text() == COURT
    assert not removal.withdrawn_badge.isVisible()
    assert removal.notes == []
    assert [note.text() for note in closing.notes] == ["Jugement\u00a0: Jugement du 28/11/2022"]
    assert sale.family_badge.property("tone") == "badge-outline"
    assert timeline.accessibleName() == "Annonces BODACC"
    assert removal.accessibleName() == (
        "20/01/2023, Radiation, Radiation du registre du commerce et des sociétés"
    )


def test_a_withdrawn_notice_is_shown_as_such(timeline: NoticeTimeline) -> None:
    sale = timeline.items[2]
    assert sale.withdrawn_badge.isVisible()
    assert sale.withdrawn_badge.text() == "Retirée"
    assert sale.summary_label.property("tone") == "notice-withdrawn"
    assert [note.text() for note in sale.notes] == [
        "En tant qu'ancien propriétaire",
        "Absente du BODACC au rafraîchissement du 12/11/2026",
    ]
    assert sale.accessibleName().endswith(", retirée")
    assert sale.property("withdrawn") is True


def test_each_notice_links_to_bodacc_and_to_its_raw_response(
    qtbot: QtBot, timeline: NoticeTimeline
) -> None:
    removal = timeline.items[0]
    assert removal.bodacc_button.text() == "bodacc.fr ↗"
    assert removal.bodacc_button.accessibleName() == (
        "Ouvrir l'annonce du 20/01/2023 sur bodacc.fr"
    )
    with qtbot.waitSignal(timeline.link_requested) as linked:
        removal.bodacc_button.click()
    assert linked.args == [REMOVAL.url]
    with qtbot.waitSignal(timeline.raw_requested) as raw:
        removal.raw_button.click()
    assert raw.args == [4]


def test_the_dots_follow_the_notices(timeline: NoticeTimeline) -> None:
    centres = timeline.dot_centres()
    assert [centre.y() for centre in centres] == sorted(centre.y() for centre in centres)
    assert len(centres) == 3
    timeline.grab()


def test_a_company_without_notices_says_so(qtbot: QtBot, icon_factory: IconFactory) -> None:
    timeline = NoticeTimeline((), icon_factory.colours_provider)
    qtbot.addWidget(timeline)
    assert timeline.items == []
    assert timeline.empty_label is not None
    assert timeline.empty_label.text() == "Aucune annonce collectée pour cette entreprise."
    timeline.grab()


def test_a_notice_without_summary_shows_its_family(
    qtbot: QtBot, icon_factory: IconFactory
) -> None:
    timeline = NoticeTimeline((replace(REMOVAL, summary=""),), icon_factory.colours_provider)
    qtbot.addWidget(timeline)
    assert timeline.items[0].summary_label.text() == "Radiation"


@pytest.fixture
def builder(investigation_connection: sqlite3.Connection) -> InvestigationBuilder:
    return InvestigationBuilder(investigation_connection)


@pytest.fixture
def scenario(builder: InvestigationBuilder) -> PlumbersScenario:
    return plumbers_scenario(builder)


def test_the_sheet_of_a_company_shows_its_notices_and_refreshes_them(
    qtbot: QtBot,
    icon_factory: IconFactory,
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
) -> None:
    builder.notice(scenario.dupont_services, NoticeFamily.REMOVAL, date(2023, 1, 20), "Radiation")
    opened: list[QUrl] = []
    sheet = EntitySheet(icon_factory, open_url=opened.append)
    qtbot.addWidget(sheet)
    details = entity_details(builder.connection, scenario.dupont_services, None)
    sheet.show_details(details)
    assert sheet.timeline is not None
    assert sheet.refresh_button is not None
    assert sheet.section_titles[3].accessibleName() == "Annonces BODACC, 1"
    assert sheet.refresh_button.accessibleName() == "Rafraîchir les annonces de DUPONT SERVICES"
    with qtbot.waitSignal(sheet.notices_refresh_requested) as requested:
        sheet.refresh_button.click()
    assert requested.args == [scenario.dupont_services, "DUPONT SERVICES"]
    item = sheet.timeline.items[0]
    item.bodacc_button.click()
    assert opened == [QUrl(item.notice.url)]
    with qtbot.waitSignal(sheet.raw_requested):
        item.raw_button.click()
    sheet.show_running({scenario.dupont_services})
    assert not sheet.refresh_button.isEnabled()
    assert not sheet.expand_button.isEnabled()
    sheet.show_details(details)
    assert sheet.refresh_button is not None
    assert not sheet.refresh_button.isEnabled()
    sheet.show_running(set())
    assert sheet.refresh_button.isEnabled()
    sheet.show_details(None)
    sheet.show_running({scenario.dupont_services})
    sheet.refresh_notices()


def test_only_companies_have_notices_in_their_sheet(
    qtbot: QtBot,
    icon_factory: IconFactory,
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
) -> None:
    sheet = EntitySheet(icon_factory)
    qtbot.addWidget(sheet)
    sheet.show_details(entity_details(builder.connection, scenario.jean, None))
    assert sheet.timeline is None
    assert sheet.refresh_button is None


def test_the_timeline_is_a_list_of_its_notices(timeline: NoticeTimeline) -> None:
    interface = interface_of(timeline)
    assert interface.role() is QAccessible.Role.List
    assert interface.text(QAccessible.Text.Name) == "Annonces BODACC"
    items = [interface.child(index) for index in range(interface.childCount())]
    assert [item.role() for item in items] == [QAccessible.Role.ListItem] * len(timeline.items)
    assert [item.text(QAccessible.Text.Name) for item in items] == [
        notice.accessibleName() for notice in timeline.items
    ]
