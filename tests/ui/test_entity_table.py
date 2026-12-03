import pytest
from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtGui import QIcon
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from lacis.design.icons import IconFactory
from lacis.details import BadgeTone
from lacis.signals.signal import Severity
from lacis.storage.entities import EntityKind
from lacis.tables import EntityRow, EntityStatus
from lacis.ui.data_table import IDENTIFIER_ROLE, SORT_ROLE, TONE_ROLE, badge_colours
from lacis.ui.entity_table import EntitiesTab, EntityColumn

ROWS = (
    EntityRow(
        "company:1",
        EntityKind.COMPANY,
        "DUPONT SERVICES",
        EntityStatus("Fermée", BadgeTone.CLOSED),
        Severity.HIGH,
        0.85,
        3,
    ),
    EntityRow(
        "company:2",
        EntityKind.COMPANY,
        "ACME PLOMBERIE",
        EntityStatus("Active", BadgeTone.ACTIVE),
        Severity.MEDIUM,
        0.9,
        5,
    ),
    EntityRow("person:1", EntityKind.PERSON, "Jean DUPONT", None, Severity.HIGH, 0.6, 1),
    EntityRow("address:1", EntityKind.ADDRESS, "12 RUE DES LILAS", None, None, None, 4),
    EntityRow(
        "foreign_company:1",
        EntityKind.FOREIGN_COMPANY,
        "DUPONT INVEST LTD",
        EntityStatus("Étranger", BadgeTone.OUTLINE),
        None,
        None,
        1,
    ),
)


@pytest.fixture
def tab(qtbot: QtBot, icon_factory: IconFactory) -> EntitiesTab:
    tab = EntitiesTab(icon_factory.colours_provider)
    qtbot.addWidget(tab)
    tab.resize(420, 500)
    tab.show_rows(ROWS)
    tab.show()

    return tab


def shown_labels(tab: EntitiesTab) -> list[str]:
    return [tab.proxy.index(row, 0).data() for row in range(tab.proxy.rowCount())]


def test_the_entities_are_sorted_by_score_by_default(tab: EntitiesTab) -> None:
    # WHEN
    labels = shown_labels(tab)

    # THEN
    assert labels[:3] == ["DUPONT SERVICES", "Jean DUPONT", "ACME PLOMBERIE"]
    assert set(labels[3:]) == {"12 RUE DES LILAS", "DUPONT INVEST LTD"}
    assert tab.sort_box.currentText() == "Score"
    assert tab.summary_label.text() == "5 entités · 3 signalées"


def test_the_entities_are_sorted_by_name(tab: EntitiesTab) -> None:
    # WHEN
    tab.sort_box.setCurrentText("Nom")

    # THEN
    assert shown_labels(tab) == [
        "12 RUE DES LILAS",
        "ACME PLOMBERIE",
        "DUPONT INVEST LTD",
        "DUPONT SERVICES",
        "Jean DUPONT",
    ]


def shown_column(tab: EntitiesTab, column: EntityColumn) -> list[str]:
    return [tab.proxy.index(row, column).data() for row in range(tab.proxy.rowCount())]


def test_the_entities_are_sorted_by_kind(tab: EntitiesTab) -> None:
    # WHEN
    tab.sort_box.setCurrentText("Type")

    # THEN
    kinds = shown_column(tab, EntityColumn.KIND)
    assert kinds == sorted(kinds, key=str.casefold)


def test_the_entities_are_sorted_by_status(tab: EntitiesTab) -> None:
    # WHEN
    tab.sort_box.setCurrentText("État")

    # THEN
    assert shown_column(tab, EntityColumn.STATUS) == ["Active", "Étranger", "Fermée", "", ""]


def test_sorting_from_the_header_follows_in_the_sort_choice(tab: EntitiesTab) -> None:
    # WHEN
    tab.table.sortByColumn(EntityColumn.NAME, Qt.SortOrder.DescendingOrder)

    # THEN
    assert tab.sort_box.currentText() == "Nom"
    assert shown_labels(tab)[0] == "Jean DUPONT"


def test_sorting_by_a_column_without_sort_choice_keeps_the_last_choice(
    tab: EntitiesTab,
) -> None:
    # GIVEN
    tab.table.sortByColumn(EntityColumn.NAME, Qt.SortOrder.DescendingOrder)

    # WHEN
    tab.table.sortByColumn(EntityColumn.LINKS, Qt.SortOrder.DescendingOrder)

    # THEN
    assert tab.sort_box.currentText() == "Nom"
    assert shown_labels(tab)[0] == "ACME PLOMBERIE"


@pytest.mark.parametrize(
    ("flagged", "text", "expected"),
    [
        (True, "", ["ACME PLOMBERIE", "DUPONT SERVICES", "Jean DUPONT"]),
        (True, " dupont ", ["DUPONT SERVICES", "Jean DUPONT"]),
        (False, " dupont ", ["DUPONT INVEST LTD", "DUPONT SERVICES", "Jean DUPONT"]),
        (
            False,
            "",
            [
                "12 RUE DES LILAS",
                "ACME PLOMBERIE",
                "DUPONT INVEST LTD",
                "DUPONT SERVICES",
                "Jean DUPONT",
            ],
        ),
    ],
    ids=["flagged", "flagged by name", "by name", "all"],
)
def test_the_entities_are_filtered_to_the_flagged_ones_and_by_name(
    tab: EntitiesTab, flagged: bool, text: str, expected: list[str]
) -> None:
    # WHEN
    tab.flagged_box.setChecked(flagged)
    tab.filter_field.setText(text)

    # THEN
    assert sorted(shown_labels(tab)) == expected


def test_choosing_a_row_chooses_its_entity(qtbot: QtBot, tab: EntitiesTab) -> None:
    # WHEN
    with qtbot.waitSignal(tab.entity_chosen) as chosen:
        tab.table.selectRow(2)

    # THEN
    assert chosen.args == ["company:2"]


def test_moving_down_the_rows_chooses_the_next_entity(qtbot: QtBot, tab: EntitiesTab) -> None:
    # GIVEN
    tab.table.selectRow(2)
    tab.table.setFocus()

    # WHEN
    with qtbot.waitSignal(tab.entity_chosen) as chosen:
        QTest.keyClick(tab.table, Qt.Key.Key_Down)

    # THEN
    assert chosen.args[0] in {"address:1", "foreign_company:1"}


def test_a_selection_made_elsewhere_is_marked_without_being_chosen_again(
    qtbot: QtBot, tab: EntitiesTab
) -> None:
    # WHEN
    with qtbot.assertNotEmitted(tab.entity_chosen):
        tab.mark_selected("person:1")

    # THEN
    assert tab.selected_identifier() == "person:1"
    assert tab.table.selectionModel().selectedRows()[0].data() == "Jean DUPONT"


def test_new_rows_keep_the_selection_without_choosing_it_again(
    qtbot: QtBot, tab: EntitiesTab
) -> None:
    # GIVEN
    tab.mark_selected("person:1")

    # WHEN
    with qtbot.assertNotEmitted(tab.entity_chosen):
        tab.show_rows(ROWS)

    # THEN
    assert tab.selected_identifier() == "person:1"


def test_marking_an_entity_missing_from_the_table_clears_the_selection(tab: EntitiesTab) -> None:
    # GIVEN
    tab.mark_selected("person:1")

    # WHEN
    tab.mark_selected("person:404")

    # THEN
    assert tab.table.selectionModel().selectedRows() == []


def test_marking_no_entity_clears_the_selection(tab: EntitiesTab) -> None:
    # GIVEN
    tab.mark_selected("person:1")

    # WHEN
    tab.mark_selected(None)

    # THEN
    assert tab.selected_identifier() is None


def test_an_invalid_current_row_chooses_nothing(qtbot: QtBot, tab: EntitiesTab) -> None:
    # WHEN
    with qtbot.assertNotEmitted(tab.entity_chosen):
        tab.choose_current(QModelIndex(), QModelIndex())

    # THEN
    assert tab.selected_identifier() is None


def test_the_controls_of_the_table_are_named(tab: EntitiesTab) -> None:
    # WHEN
    names = [
        widget.accessibleName()
        for widget in (tab.table, tab.filter_field, tab.flagged_box, tab.sort_box)
    ]

    # THEN
    assert names == [
        "Entités de l'enquête",
        "Filtrer les entités par nom",
        "N'afficher que les entités signalées",
        "Trier les entités par",
    ]


def test_the_table_is_reached_with_the_keyboard(tab: EntitiesTab) -> None:
    # WHEN
    following = tab.filter_field.nextInFocusChain()

    # THEN
    assert following is tab.sort_box
    assert not tab.table.tabKeyNavigation()


def test_the_cells_speak_their_content(tab: EntitiesTab) -> None:
    # GIVEN
    model = tab.model
    spoken = Qt.ItemDataRole.AccessibleTextRole

    # WHEN
    dupont = model.index(0, EntityColumn.NAME)

    # THEN
    assert dupont.data(spoken) == "DUPONT SERVICES, Entreprise"
    assert isinstance(dupont.data(Qt.ItemDataRole.DecorationRole), QIcon)
    assert dupont.data(IDENTIFIER_ROLE) == "company:1"
    assert dupont.data(TONE_ROLE) is None
    assert dupont.data(Qt.ItemDataRole.EditRole) is None
    assert model.index(0, EntityColumn.STATUS).data(TONE_ROLE) == "closed"
    assert model.index(0, EntityColumn.SCORE).data() == "0,85 · forte"
    assert model.index(0, EntityColumn.SCORE).data(TONE_ROLE) == "high"
    assert model.index(0, EntityColumn.SCORE).data(spoken) == "score 0,85, gravité forte"
    assert model.index(0, EntityColumn.SCORE).data(Qt.ItemDataRole.TextAlignmentRole) == (
        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
    )
    assert model.index(0, EntityColumn.LINKS).data(spoken) == "3 liens"
    assert model.index(2, EntityColumn.LINKS).data(spoken) == "1 lien"
    assert model.index(2, EntityColumn.STATUS).data(spoken) == "sans état"
    assert model.index(2, EntityColumn.KIND).data(spoken) == "Personne"
    assert model.index(3, EntityColumn.LINKS).data(SORT_ROLE) == 4.0


def test_the_table_is_flat_and_names_its_columns(tab: EntitiesTab) -> None:
    # GIVEN
    model = tab.model

    # WHEN
    headers = [model.headerData(column, Qt.Orientation.Horizontal) for column in EntityColumn]

    # THEN
    assert headers == ["Entité", "Type", "État", "Score", "Liens", "Note", "Verdict"]
    assert tab.table.isColumnHidden(EntityColumn.KIND)
    assert model.headerData(0, Qt.Orientation.Vertical) is None
    assert model.data(QModelIndex()) is None
    dupont = model.index(0, EntityColumn.NAME)
    assert model.rowCount(dupont) == 0
    assert model.columnCount(dupont) == 0


def test_the_badges_are_painted(tab: EntitiesTab) -> None:
    # WHEN
    image = tab.table.grab()

    # THEN
    assert not image.isNull()


def test_an_unknown_tone_gets_a_neutral_badge(icon_factory: IconFactory) -> None:
    # GIVEN
    colours = icon_factory.colours_provider()

    # WHEN
    found = badge_colours(colours, "unknown")

    # THEN
    assert found == (None, colours.strong_border, colours.muted_text)


def test_an_information_badge_is_written_in_the_information_colour(
    icon_factory: IconFactory,
) -> None:
    # GIVEN
    colours = icon_factory.colours_provider()

    # WHEN
    _, _, text = badge_colours(colours, "information")

    # THEN
    assert text == colours.information


def test_the_icon_of_a_kind_is_made_once(tab: EntitiesTab) -> None:
    # GIVEN
    kind_icons = tab.model.kind_icons

    # WHEN
    first, second = (kind_icons.icon(EntityKind.PERSON) for _ in range(2))

    # THEN
    assert first is second
