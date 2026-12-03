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
    # WHEN
    removal, closing, sale = timeline.items

    # THEN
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
    # WHEN
    sale = timeline.items[2]

    # THEN
    assert sale.withdrawn_badge.isVisible()
    assert sale.withdrawn_badge.text() == "Retirée"
    assert sale.summary_label.property("tone") == "notice-withdrawn"
    assert [note.text() for note in sale.notes] == [
        "En tant qu'ancien propriétaire",
        "Absente du BODACC au rafraîchissement du 12/11/2026",
    ]
    assert sale.accessibleName().endswith(", retirée")
    assert sale.property("withdrawn") is True


def test_each_notice_has_a_link_to_bodacc(timeline: NoticeTimeline) -> None:
    # WHEN
    removal = timeline.items[0]

    # THEN
    assert removal.bodacc_button.text() == "bodacc.fr ↗"
    assert removal.bodacc_button.accessibleName() == (
        "Ouvrir l'annonce du 20/01/2023 sur bodacc.fr"
    )


def test_the_link_of_a_notice_asks_to_open_it_on_bodacc(
    qtbot: QtBot, timeline: NoticeTimeline
) -> None:
    # WHEN
    with qtbot.waitSignal(timeline.link_requested) as linked:
        timeline.items[0].bodacc_button.click()

    # THEN
    assert linked.args == [REMOVAL.url]


def test_each_notice_asks_for_its_raw_response(qtbot: QtBot, timeline: NoticeTimeline) -> None:
    # WHEN
    with qtbot.waitSignal(timeline.raw_requested) as raw:
        timeline.items[0].raw_button.click()

    # THEN
    assert raw.args == [4]


def test_the_dots_follow_the_notices(timeline: NoticeTimeline) -> None:
    # WHEN
    centres = timeline.dot_centres()

    # THEN
    assert [centre.y() for centre in centres] == sorted(centre.y() for centre in centres)
    assert len(centres) == 3


def test_the_timeline_is_painted(timeline: NoticeTimeline) -> None:
    # WHEN
    picture = timeline.grab()

    # THEN
    assert not picture.isNull()


def test_a_company_without_notices_says_so(qtbot: QtBot, icon_factory: IconFactory) -> None:
    # WHEN
    timeline = NoticeTimeline((), icon_factory.colours_provider)
    qtbot.addWidget(timeline)

    # THEN
    assert timeline.items == []
    assert timeline.empty_label is not None
    assert timeline.empty_label.text() == "Aucune annonce collectée pour cette entreprise."


def test_an_empty_timeline_is_painted(qtbot: QtBot, icon_factory: IconFactory) -> None:
    # GIVEN
    timeline = NoticeTimeline((), icon_factory.colours_provider)
    qtbot.addWidget(timeline)

    # WHEN
    picture = timeline.grab()

    # THEN
    assert not picture.isNull()


def company_sheet(
    qtbot: QtBot,
    icon_factory: IconFactory,
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
    opened: list[QUrl],
) -> EntitySheet:
    builder.notice(scenario.dupont_services, NoticeFamily.REMOVAL, date(2023, 1, 20), "Radiation")
    sheet = EntitySheet(icon_factory, open_url=opened.append)
    qtbot.addWidget(sheet)
    sheet.show_details(entity_details(builder.connection, scenario.dupont_services, None))

    return sheet


def test_a_notice_without_summary_shows_its_family(
    qtbot: QtBot, icon_factory: IconFactory
) -> None:
    # WHEN
    timeline = NoticeTimeline((replace(REMOVAL, summary=""),), icon_factory.colours_provider)
    qtbot.addWidget(timeline)

    # THEN
    assert timeline.items[0].summary_label.text() == "Radiation"


@pytest.fixture
def builder(investigation_connection: sqlite3.Connection) -> InvestigationBuilder:
    return InvestigationBuilder(investigation_connection)


@pytest.fixture
def scenario(builder: InvestigationBuilder) -> PlumbersScenario:
    return plumbers_scenario(builder)


def test_the_sheet_of_a_company_shows_its_notices(
    qtbot: QtBot,
    icon_factory: IconFactory,
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
) -> None:
    # GIVEN
    builder.notice(scenario.dupont_services, NoticeFamily.REMOVAL, date(2023, 1, 20), "Radiation")
    sheet = EntitySheet(icon_factory)
    qtbot.addWidget(sheet)

    # WHEN
    sheet.show_details(entity_details(builder.connection, scenario.dupont_services, None))

    # THEN
    assert sheet.timeline is not None
    assert sheet.refresh_button is not None
    assert sheet.section_titles[3].accessibleName() == "Annonces BODACC, 1"
    assert sheet.refresh_button.accessibleName() == "Rafraîchir les annonces de DUPONT SERVICES"


def test_the_sheet_of_a_company_asks_to_refresh_its_notices(
    qtbot: QtBot,
    icon_factory: IconFactory,
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
) -> None:
    # GIVEN
    sheet = company_sheet(qtbot, icon_factory, builder, scenario, [])
    assert sheet.refresh_button is not None

    # WHEN
    with qtbot.waitSignal(sheet.notices_refresh_requested) as requested:
        sheet.refresh_button.click()

    # THEN
    assert requested.args == [scenario.dupont_services, "DUPONT SERVICES"]


def test_a_notice_of_the_sheet_opens_on_bodacc(
    qtbot: QtBot,
    icon_factory: IconFactory,
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
) -> None:
    # GIVEN
    opened: list[QUrl] = []
    sheet = company_sheet(qtbot, icon_factory, builder, scenario, opened)
    assert sheet.timeline is not None
    item = sheet.timeline.items[0]

    # WHEN
    item.bodacc_button.click()

    # THEN
    assert opened == [QUrl(item.notice.url)]


def test_a_notice_of_the_sheet_asks_for_its_raw_response(
    qtbot: QtBot,
    icon_factory: IconFactory,
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
) -> None:
    # GIVEN
    sheet = company_sheet(qtbot, icon_factory, builder, scenario, [])
    assert sheet.timeline is not None

    # WHEN
    with qtbot.waitSignal(sheet.raw_requested) as raw:
        sheet.timeline.items[0].raw_button.click()

    # THEN
    assert raw.signal_triggered


def test_a_running_refresh_disables_the_buttons_of_the_sheet(
    qtbot: QtBot,
    icon_factory: IconFactory,
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
) -> None:
    # GIVEN
    sheet = company_sheet(qtbot, icon_factory, builder, scenario, [])

    # WHEN
    sheet.show_running({scenario.dupont_services})

    # THEN
    assert sheet.refresh_button is not None
    assert not sheet.refresh_button.isEnabled()
    assert not sheet.expand_button.isEnabled()


def test_a_running_refresh_stays_shown_when_the_company_is_shown_again(
    qtbot: QtBot,
    icon_factory: IconFactory,
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
) -> None:
    # GIVEN
    sheet = company_sheet(qtbot, icon_factory, builder, scenario, [])
    sheet.show_running({scenario.dupont_services})
    details = entity_details(builder.connection, scenario.dupont_services, None)

    # WHEN
    sheet.show_details(details)

    # THEN
    assert sheet.refresh_button is not None
    assert not sheet.refresh_button.isEnabled()


def test_a_finished_refresh_enables_the_button_again(
    qtbot: QtBot,
    icon_factory: IconFactory,
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
) -> None:
    # GIVEN
    sheet = company_sheet(qtbot, icon_factory, builder, scenario, [])
    sheet.show_running({scenario.dupont_services})

    # WHEN
    sheet.show_running(set())

    # THEN
    assert sheet.refresh_button is not None
    assert sheet.refresh_button.isEnabled()


def test_an_empty_sheet_refreshes_nothing(
    qtbot: QtBot,
    icon_factory: IconFactory,
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
) -> None:
    # GIVEN
    sheet = company_sheet(qtbot, icon_factory, builder, scenario, [])
    sheet.show_details(None)
    sheet.show_running({scenario.dupont_services})
    requested: list[tuple[str, str]] = []
    sheet.notices_refresh_requested.connect(
        lambda identifier, name: requested.append((identifier, name))
    )

    # WHEN
    sheet.refresh_notices()

    # THEN
    assert requested == []
    assert not sheet.can_expand()


def test_only_companies_have_notices_in_their_sheet(
    qtbot: QtBot,
    icon_factory: IconFactory,
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
) -> None:
    # GIVEN
    sheet = EntitySheet(icon_factory)
    qtbot.addWidget(sheet)

    # WHEN
    sheet.show_details(entity_details(builder.connection, scenario.jean, None))

    # THEN
    assert sheet.timeline is None
    assert sheet.refresh_button is None


def test_the_timeline_is_a_list_of_its_notices(timeline: NoticeTimeline) -> None:
    # WHEN
    interface = interface_of(timeline)

    # THEN
    assert interface.role() is QAccessible.Role.List
    assert interface.text(QAccessible.Text.Name) == "Annonces BODACC"
    items = [interface.child(index) for index in range(interface.childCount())]
    assert [item.role() for item in items] == [QAccessible.Role.ListItem] * len(timeline.items)
    assert [item.text(QAccessible.Text.Name) for item in items] == [
        notice.accessibleName() for notice in timeline.items
    ]
