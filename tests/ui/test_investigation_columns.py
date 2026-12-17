from dataclasses import replace

from PySide6.QtCore import QObject
from PySide6.QtGui import QAccessible
from PySide6.QtWidgets import QWidget
from pytestqt.qtbot import QtBot

from accessibility_checks import interface_of, press
from lacis.collectors.freeze_records import FrozenRecord
from lacis.design.icons import IconFactory
from lacis.graph.leads import Lead
from lacis.identity.freeze_matches import FreezeMatch
from lacis.identity.homonyms import (
    Confidence,
    FirstNameRelation,
    HomonymPair,
    HomonymProposal,
    PersonIdentity,
)
from lacis.overview import InvestigationOverview
from lacis.storage.entities import EntityKind
from lacis.ui.accessibility import AccessibleInterfaces, DescribedWidget, described_interface
from lacis.ui.investigation_columns import (
    DETAILS_MINIMUM_WIDTH,
    GRAPH_MINIMUM_WIDTH,
    QUEUE_MINIMUM_WIDTH,
    DetailsPanel,
    GraphArea,
    QueueColumn,
    QueueRail,
    queue_summary,
)


def person(index: int) -> PersonIdentity:
    return PersonIdentity(f"person:{index}", f"Jean DUPONT {index}", "DUPONT", ("JEAN",), None)


def overview_with(homonyms: int, leads: int) -> InvestigationOverview:
    proposals = tuple(
        HomonymProposal(
            HomonymPair(person(2 * index), person(2 * index + 1), FirstNameRelation.SAME),
            Confidence.WEAK,
            ("Même nom de famille",),
        )
        for index in range(homonyms)
    )
    unexpanded = tuple(
        Lead(f"company:10000000{index}", EntityKind.COMPANY, f"SOCIETE {index}", "Raison")
        for index in range(leads)
    )

    return InvestigationOverview(9, 8, 1, None, proposals=proposals, unexpanded=unexpanded)


def overview() -> InvestigationOverview:
    return overview_with(homonyms=0, leads=2)


def test_the_queue_column_has_a_title_and_a_minimum_width(
    qtbot: QtBot, icon_factory: IconFactory
) -> None:
    # WHEN
    column = QueueColumn(icon_factory)
    qtbot.addWidget(column)

    # THEN
    assert column.title_label.text() == "À EXAMINER"
    assert column.title_label.accessibleName() == "À examiner"
    assert column.minimumWidth() == QUEUE_MINIMUM_WIDTH


def test_the_queue_column_sums_up_what_is_left_to_examine(
    qtbot: QtBot, icon_factory: IconFactory
) -> None:
    # GIVEN
    column = QueueColumn(icon_factory)
    qtbot.addWidget(column)

    # WHEN
    column.show_overview(overview())

    # THEN
    assert column.summary_label.text() == "signaux indisponibles, 0 homonyme, 2 pistes"


def test_the_queue_summary_counts_signals_homonyms_and_leads() -> None:
    # WHEN
    summary = queue_summary(overview_with(homonyms=2, leads=1))

    # THEN
    assert summary == "signaux indisponibles, 2 homonymes, 1 piste"


def test_the_graph_area_waits_for_the_graph(qtbot: QtBot, icon_factory: IconFactory) -> None:
    # GIVEN
    area = GraphArea(icon_factory)
    qtbot.addWidget(area)

    # WHEN
    area.show()

    # THEN
    assert area.minimumWidth() == GRAPH_MINIMUM_WIDTH
    assert area.empty_label.text() == "Le graphe de l'enquête s'affichera ici."
    assert area.empty_label.isVisible()
    assert not area.legend.isVisible()


def test_the_details_panel_has_its_four_tabs(qtbot: QtBot, icon_factory: IconFactory) -> None:
    # WHEN
    panel = DetailsPanel(icon_factory)
    qtbot.addWidget(panel)

    # THEN
    assert panel.minimumWidth() == DETAILS_MINIMUM_WIDTH
    assert [panel.tabs.tabText(index) for index in range(panel.tabs.count())] == [
        "Fiche",
        "Signaux",
        "Entités",
        "Journal",
    ]
    assert panel.tabs.accessibleName() == "Panneau de détails"


def test_the_queue_column_can_be_collapsed_with_a_named_button(
    qtbot: QtBot, icon_factory: IconFactory
) -> None:
    # WHEN
    column = QueueColumn(icon_factory)
    qtbot.addWidget(column)

    # THEN
    assert column.collapse_button.accessibleName() == "Replier la colonne À examiner"
    assert column.collapse_button.toolTip() == "Replier"


def test_the_rail_names_the_collapsed_queue(qtbot: QtBot, icon_factory: IconFactory) -> None:
    # GIVEN
    rail = QueueRail(icon_factory)
    qtbot.addWidget(rail)

    # WHEN
    rail.show()

    # THEN
    assert rail.accessibleName() == "Colonne À examiner repliée"
    assert rail.expand_button.accessibleName() == "Déplier la colonne À examiner"


def test_the_rail_shows_the_signal_count_and_describes_the_queue(
    qtbot: QtBot, icon_factory: IconFactory
) -> None:
    # GIVEN
    rail = QueueRail(icon_factory)
    qtbot.addWidget(rail)
    rail.show()

    # WHEN
    rail.show_overview(overview_with(homonyms=0, leads=2))

    # THEN
    assert not rail.count_label.isVisible()
    assert rail.expand_button.accessibleDescription() == (
        "signaux indisponibles, 0 homonyme, 2 pistes"
    )


def test_the_collapse_buttons_tell_whether_the_queue_is_expanded(
    qtbot: QtBot, icon_factory: IconFactory
) -> None:
    # GIVEN
    column = QueueColumn(icon_factory)
    rail = QueueRail(icon_factory)
    qtbot.addWidget(column)
    qtbot.addWidget(rail)

    # WHEN
    collapse = interface_of(column.collapse_button)
    expand = interface_of(rail.expand_button)

    # THEN
    assert (collapse.role(), expand.role()) == (QAccessible.Role.Button, QAccessible.Role.Button)
    assert (collapse.state().expandable, collapse.state().expanded) == (True, True)
    assert (expand.state().expandable, expand.state().expanded) == (True, False)


def test_the_collapse_button_is_pressed_through_its_interface(
    qtbot: QtBot, icon_factory: IconFactory
) -> None:
    # GIVEN
    column = QueueColumn(icon_factory)
    qtbot.addWidget(column)

    # WHEN
    with qtbot.waitSignal(column.collapse_button.clicked) as clicked:
        press(column.collapse_button)

    # THEN
    assert clicked.signal_triggered


def test_a_widget_without_a_role_is_not_described(qtbot: QtBot) -> None:
    # GIVEN
    widget = QWidget()
    qtbot.addWidget(widget)

    # WHEN
    interface = described_interface("QWidget", widget)

    # THEN
    assert interface is None


def test_an_object_that_is_not_a_widget_is_not_described() -> None:
    # WHEN
    interface = described_interface("QObject", QObject())

    # THEN
    assert interface is None


def test_a_widget_without_a_role_keeps_the_interface_of_qt(qtbot: QtBot) -> None:
    # GIVEN
    widget = QWidget()
    qtbot.addWidget(widget)

    # WHEN
    AccessibleInterfaces.install()

    # THEN
    assert not isinstance(interface_of(widget), DescribedWidget)


def test_the_queue_summary_counts_the_matches_with_the_register_of_freezes() -> None:
    # GIVEN
    record = FrozenRecord(90001, "Personne physique", "MARTIN", ("Paul",))
    match = FreezeMatch("person:1", "Paul MARTIN", EntityKind.PERSON, record, Confidence.WEAK, ())

    # WHEN
    summary = queue_summary(replace(overview_with(homonyms=0, leads=1), freeze_proposals=(match,)))

    # THEN
    assert summary == "signaux indisponibles, 0 homonyme, 1 gel à vérifier, 1 piste"
