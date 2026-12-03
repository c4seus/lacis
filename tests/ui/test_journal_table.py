from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from lacis.design.icons import IconFactory
from lacis.storage.collection_log import RequestStatus
from lacis.storage.responses import ResponseSource
from lacis.tables import NO_SCORE_TEXT, LogRow
from lacis.ui.data_table import IDENTIFIER_ROLE, TONE_ROLE
from lacis.ui.journal_table import JournalTab, LogColumn

REQUESTED_AT = datetime(2026, 11, 2, 8, 9, 31, tzinfo=UTC)
ENDPOINT = "https://recherche-entreprises.api.gouv.fr/search"
SPOKEN = Qt.ItemDataRole.AccessibleTextRole
ROWS = (
    LogRow(
        1,
        REQUESTED_AT,
        ResponseSource.COMPANY_REGISTER,
        ENDPOINT,
        200,
        timedelta(milliseconds=184),
        False,
        RequestStatus.SUCCEEDED,
        response_identifier=7,
        parameters={"q": "111111111"},
        fingerprint="a" * 64,
    ),
    LogRow(
        2,
        REQUESTED_AT + timedelta(seconds=5),
        ResponseSource.COMPANY_REGISTER,
        ENDPOINT,
        None,
        timedelta(milliseconds=2),
        True,
        RequestStatus.SUCCEEDED,
        response_identifier=7,
        parameters={"q": "111111111"},
        fingerprint="a" * 64,
    ),
    LogRow(
        3,
        REQUESTED_AT + timedelta(seconds=10),
        ResponseSource.BODACC,
        "https://bodacc-datadila.opendatasoft.com/api/records",
        503,
        timedelta(milliseconds=30),
        False,
        RequestStatus.FAILED,
        error="Le service BODACC est indisponible.",
    ),
    LogRow(
        4,
        REQUESTED_AT + timedelta(seconds=12),
        ResponseSource.BODACC,
        "https://bodacc-datadila.opendatasoft.com/api/records",
        None,
        timedelta(milliseconds=30),
        False,
        RequestStatus.FAILED,
        error="Le service BODACC est injoignable.",
    ),
)


@pytest.fixture
def tab(qtbot: QtBot, icon_factory: IconFactory) -> JournalTab:
    tab = JournalTab(icon_factory.colours_provider)
    qtbot.addWidget(tab)
    tab.resize(420, 400)
    tab.show_rows(ROWS)
    tab.show()
    return tab


def cell(tab: JournalTab, row: int, column: LogColumn, role: int = 0) -> object:
    return tab.proxy.index(row, column).data(role)


def test_the_log_shows_the_most_recent_requests_first(tab: JournalTab) -> None:
    # WHEN
    statuses = [cell(tab, row, LogColumn.STATUS) for row in range(4)]
    # THEN
    assert statuses == ["Échec", "503", NO_SCORE_TEXT, "200"]
    assert cell(tab, 3, LogColumn.REQUEST) == "Recherche · 111111111"
    assert cell(tab, 2, LogColumn.ORIGIN) == "cache"
    assert cell(tab, 3, LogColumn.TIME) == REQUESTED_AT.astimezone().strftime("%H:%M:%S")
    assert tab.summary_label.text() == "4 requêtes · 1 servie par le cache · 2 échecs"


def test_the_log_can_be_sorted_by_request(tab: JournalTab) -> None:
    # WHEN
    tab.table.sortByColumn(LogColumn.REQUEST, Qt.SortOrder.AscendingOrder)
    # THEN
    assert cell(tab, 0, LogColumn.REQUEST) == "BODACC · /api/records"


def test_the_log_is_named_for_a_screen_reader(tab: JournalTab) -> None:
    # WHEN
    table = tab.table
    # THEN
    assert table.accessibleName() == "Journal de collecte"
    assert not table.tabKeyNavigation()


@pytest.mark.parametrize(
    ("row", "column", "role", "expected"),
    [
        (3, LogColumn.TIME, SPOKEN, ROWS[0].full_time),
        (3, LogColumn.STATUS, SPOKEN, "200, requête réussie"),
        (0, LogColumn.STATUS, SPOKEN, "Échec, requête en échec"),
        (2, LogColumn.ORIGIN, SPOKEN, "servie par le cache"),
        (3, LogColumn.REQUEST, SPOKEN, "Recherche · 111111111"),
        (3, LogColumn.REQUEST, Qt.ItemDataRole.ToolTipRole, ROWS[0].description),
    ],
)
def test_each_cell_is_described_for_a_screen_reader(
    tab: JournalTab, row: int, column: LogColumn, role: int, expected: str
) -> None:
    # WHEN
    described = cell(tab, row, column, role)
    # THEN
    assert described == expected


@pytest.mark.parametrize(
    ("row", "column", "tone"),
    [
        (3, LogColumn.STATUS, "active"),
        (1, LogColumn.STATUS, "high"),
        (0, LogColumn.STATUS, "high"),
        (2, LogColumn.STATUS, None),
        (2, LogColumn.ORIGIN, "information"),
        (3, LogColumn.ORIGIN, "outline"),
        (3, LogColumn.REQUEST, None),
    ],
)
def test_each_cell_carries_its_tone(
    tab: JournalTab, row: int, column: LogColumn, tone: str | None
) -> None:
    # WHEN
    carried = cell(tab, row, column, TONE_ROLE)
    # THEN
    assert carried == tone


@pytest.mark.parametrize(
    ("role", "expected"), [(IDENTIFIER_ROLE, 7), (Qt.ItemDataRole.DecorationRole, None)]
)
def test_a_request_cell_holds_its_response_and_no_icon(
    tab: JournalTab, role: int, expected: int | None
) -> None:
    # WHEN
    held = cell(tab, 3, LogColumn.REQUEST, role)
    # THEN
    assert held == expected


def test_the_cells_have_no_children(tab: JournalTab) -> None:
    # GIVEN
    model = tab.model
    # WHEN
    parent = model.index(0, 0)
    # THEN
    assert model.rowCount(parent) == 0
    assert model.columnCount(parent) == 0


def test_an_invalid_index_has_no_data(tab: JournalTab) -> None:
    # WHEN
    data = tab.model.data(QModelIndex())
    # THEN
    assert data is None


def test_the_columns_have_headers_and_the_rows_none(tab: JournalTab) -> None:
    # GIVEN
    model = tab.model
    # WHEN
    headers = [model.headerData(column, Qt.Orientation.Horizontal) for column in LogColumn]
    # THEN
    assert headers == ["Heure", "Requête", "Statut", "Origine"]
    assert model.headerData(0, Qt.Orientation.Vertical) is None


def test_the_log_is_painted(tab: JournalTab) -> None:
    # WHEN
    picture = tab.table.grab()
    # THEN
    assert not picture.isNull()


def test_the_raw_response_button_waits_for_a_request_with_a_response(tab: JournalTab) -> None:
    # WHEN
    button = tab.raw_button
    # THEN
    assert not button.isEnabled()
    assert button.toolTip() == "Cette requête n'a pas enregistré de réponse."


@pytest.mark.parametrize(
    "open_raw_response",
    [
        lambda tab: tab.raw_button.click(),
        lambda tab: tab.open_current(),
        lambda tab: tab.table.activated.emit(tab.proxy.index(0, 0)),
    ],
    ids=["button", "current", "activation"],
)
def test_a_request_without_response_opens_nothing(
    tab: JournalTab, open_raw_response: Callable[[JournalTab], object]
) -> None:
    # GIVEN
    requested: list[int] = []
    tab.raw_requested.connect(requested.append)
    tab.table.selectRow(0)
    # WHEN
    open_raw_response(tab)
    # THEN
    assert requested == []
    assert not tab.raw_button.isEnabled()


def test_a_request_with_a_response_enables_the_button(tab: JournalTab) -> None:
    # WHEN
    tab.table.selectRow(3)
    # THEN
    assert tab.raw_button.isEnabled()
    assert tab.raw_button.toolTip() == ""


@pytest.mark.parametrize(
    "open_raw_response",
    [
        lambda tab: tab.raw_button.click(),
        lambda tab: tab.table.activated.emit(tab.proxy.index(3, 0)),
    ],
    ids=["button", "activation"],
)
def test_the_raw_response_of_a_request_is_asked_for(
    tab: JournalTab, open_raw_response: Callable[[JournalTab], object]
) -> None:
    # GIVEN
    requested: list[int] = []
    tab.raw_requested.connect(requested.append)
    tab.table.selectRow(3)
    # WHEN
    open_raw_response(tab)
    # THEN
    assert requested == [7]


def test_the_keyboard_moves_to_the_previous_request(tab: JournalTab) -> None:
    # GIVEN
    tab.table.selectRow(3)
    tab.table.setFocus()
    # WHEN
    QTest.keyClick(tab.table, Qt.Key.Key_Up)
    # THEN
    assert tab.table.currentIndex().row() == 2
    assert tab.current_response() == 7


def test_an_empty_log_says_so_and_opens_nothing(tab: JournalTab) -> None:
    # GIVEN
    tab.table.selectRow(3)
    # WHEN
    tab.show_rows(())
    # THEN
    assert tab.summary_label.text() == "Aucune requête pour l'instant"
    assert not tab.raw_button.isEnabled()
