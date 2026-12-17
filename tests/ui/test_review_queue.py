import sqlite3
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from accessibility_checks import interface_of
from freeze_registers import kept_register, listed_company, listed_person
from graph_scenario import PlumbersScenario, phoenix_report, plumbers_scenario
from investigation_builder import InvestigationBuilder
from lacis.design.icons import IconFactory
from lacis.overview import overview_of
from lacis.review import ReviewQueue, review_queue
from lacis.storage.freeze_decisions import FreezeDecision
from lacis.storage.homonym_decisions import HomonymDecision
from lacis.ui.review_queue import QueueRow, ReviewQueueList


def group_titles(review_list: ReviewQueueList) -> list[str]:
    return [label.accessibleName() for label in review_list.group_labels]


def queue_order(queue: ReviewQueue) -> list[str]:
    return [
        *(entity.identifier for group in queue.signal_groups for entity in group.entities),
        *(entry.first.identifier for entry in queue.homonyms),
        *(lead.identifier for lead in queue.leads),
    ]


@pytest.fixture
def builder(investigation_connection: sqlite3.Connection) -> InvestigationBuilder:
    return InvestigationBuilder(investigation_connection)


@pytest.fixture
def scenario(builder: InvestigationBuilder) -> PlumbersScenario:
    scenario = plumbers_scenario(builder)
    builder.person("Marie", "DUPONT")
    builder.person("Marie Claire", "DUPONT")

    return scenario


@pytest.fixture
def queue(builder: InvestigationBuilder, scenario: PlumbersScenario) -> ReviewQueue:
    overview = overview_of(builder.connection, None)

    return review_queue(replace(overview, report=phoenix_report(scenario)))


@pytest.fixture
def review_list(qtbot: QtBot, icon_factory: IconFactory, queue: ReviewQueue) -> ReviewQueueList:
    review_list = ReviewQueueList(icon_factory.colours_provider)
    qtbot.addWidget(review_list)
    review_list.resize(320, 800)
    review_list.show()
    review_list.show_queue(queue)

    return review_list


def test_the_queue_shows_its_four_sections(
    review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    # WHEN
    titles = group_titles(review_list)

    # THEN
    assert titles == [
        "Schéma phénix · forte",
        "Homonymes à vérifier",
        "Gels des avoirs à vérifier",
        "Pistes non étendues",
    ]
    assert [label.text() for label in review_list.group_labels] == [
        "SCHÉMA PHÉNIX · FORTE",
        "HOMONYMES À VÉRIFIER",
        "GELS DES AVOIRS À VÉRIFIER",
        "PISTES NON ÉTENDUES",
    ]
    assert [row.entity.identifier for row in review_list.rows] == queue_order(queue)


def test_a_signal_row_shows_the_entity_its_score_and_explanation(
    review_list: ReviewQueueList, scenario: PlumbersScenario
) -> None:
    # WHEN
    row = next(row for row in review_list.rows if row.entity.identifier == scenario.acme)

    # THEN
    assert row.title_label.text() == "ACME PLOMBERIE"
    assert row.score_label.text() == "0,85"
    assert row.detail_label.text() == "Indice du signal sur DUPONT SERVICES"
    assert row.accessibleName() == "ACME PLOMBERIE, entreprise, score 0,85"
    assert row.accessibleDescription() == "Indice du signal sur DUPONT SERVICES"


def test_a_homonym_row_offers_both_decisions(
    review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    # GIVEN
    [entry] = queue.homonyms

    # WHEN
    same, different = review_list.decision_buttons

    # THEN
    assert (same.text(), different.text()) == ("Même personne", "Personne différente")
    assert same.accessibleName() == f"Même personne\u00a0: {entry.title}"


@pytest.mark.parametrize(
    ("position", "decision"),
    [(0, HomonymDecision.SAME_PERSON), (1, HomonymDecision.DIFFERENT_PERSON)],
    ids=["same", "different"],
)
def test_each_decision_of_a_homonym_row_is_asked_for(
    qtbot: QtBot,
    review_list: ReviewQueueList,
    queue: ReviewQueue,
    position: int,
    decision: HomonymDecision,
) -> None:
    # GIVEN
    [entry] = queue.homonyms

    # WHEN
    with qtbot.waitSignal(review_list.decision_requested) as decided:
        review_list.decision_buttons[position].click()

    # THEN
    people = (entry.first.identifier, entry.second.identifier)
    labels = (entry.first.label, entry.second.label)
    assert decided.args == [people, labels, decision]


def test_a_homonym_row_gives_its_confidence_instead_of_a_score(
    review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    # GIVEN
    [entry] = queue.homonyms

    # WHEN
    row = next(row for row in review_list.rows if row.title_label.text() == entry.title)

    # THEN
    assert row.accessibleName() == f"{entry.title}, confiance probable"
    assert not row.score_label.isVisible()


def test_a_lead_row_offers_to_expand_it(
    review_list: ReviewQueueList, scenario: PlumbersScenario
) -> None:
    # WHEN
    button = review_list.expand_buttons[scenario.holding]

    # THEN
    assert button.text() == "Étendre"
    assert button.accessibleName() == "Étendre HOLDING DUPONT"


def test_a_lead_row_asks_to_expand_it(
    qtbot: QtBot, review_list: ReviewQueueList, scenario: PlumbersScenario
) -> None:
    # WHEN
    with qtbot.waitSignal(review_list.expansion_requested) as requested:
        review_list.expand_buttons[scenario.holding].click()

    # THEN
    assert requested.args == [scenario.holding, "HOLDING DUPONT"]


def test_a_running_expansion_disables_its_button_until_it_ends(
    review_list: ReviewQueueList, scenario: PlumbersScenario
) -> None:
    # WHEN
    review_list.show_expanding({scenario.holding})

    # THEN
    button = review_list.expand_buttons[scenario.holding]
    assert (button.isEnabled(), button.text()) == (False, "Extension…")


def test_a_running_expansion_stays_shown_when_the_queue_is_shown_again(
    review_list: ReviewQueueList, queue: ReviewQueue, scenario: PlumbersScenario
) -> None:
    # GIVEN
    review_list.show_expanding({scenario.holding})

    # WHEN
    review_list.show_queue(queue)

    # THEN
    assert not review_list.expand_buttons[scenario.holding].isEnabled()


def test_an_ended_expansion_enables_its_button_again(
    review_list: ReviewQueueList, scenario: PlumbersScenario
) -> None:
    # GIVEN
    review_list.show_expanding({scenario.holding})

    # WHEN
    review_list.show_expanding(set())

    # THEN
    assert review_list.expand_buttons[scenario.holding].isEnabled()


def row_of(review_list: ReviewQueueList, identifier: str) -> QueueRow:
    return next(row for row in review_list.rows if row.entity.identifier == identifier)


@pytest.mark.parametrize(
    "choose",
    [
        lambda row: QTest.mouseClick(row, Qt.MouseButton.LeftButton),
        lambda row: QTest.keyClick(row, Qt.Key.Key_Return),
        lambda row: QTest.keyClick(row, Qt.Key.Key_Space),
    ],
    ids=["click", "return", "space"],
)
def test_choosing_a_row_with_the_mouse_or_the_keyboard_tells_who_listens(
    qtbot: QtBot,
    review_list: ReviewQueueList,
    scenario: PlumbersScenario,
    choose: Callable[[QueueRow], None],
) -> None:
    # GIVEN
    row = row_of(review_list, scenario.acme)

    # WHEN
    with qtbot.waitSignal(review_list.entity_chosen) as chosen:
        choose(row)

    # THEN
    assert chosen.args == [scenario.acme]


@pytest.mark.parametrize(
    "touch",
    [
        lambda row: QTest.keyClick(row, Qt.Key.Key_A),
        lambda row: QTest.mouseClick(row, Qt.MouseButton.RightButton),
    ],
    ids=["other key", "right click"],
)
def test_other_keys_and_buttons_choose_nothing(
    review_list: ReviewQueueList, scenario: PlumbersScenario, touch: Callable[[QueueRow], None]
) -> None:
    # GIVEN
    row = row_of(review_list, scenario.acme)
    chosen: list[str] = []
    review_list.entity_chosen.connect(chosen.append)

    # WHEN
    touch(row)

    # THEN
    assert chosen == []


def test_a_row_takes_the_focus_with_tab(
    review_list: ReviewQueueList, scenario: PlumbersScenario
) -> None:
    # WHEN
    row = row_of(review_list, scenario.acme)

    # THEN
    assert row.focusPolicy() & Qt.FocusPolicy.TabFocus


def selected_rows(review_list: ReviewQueueList) -> list[str]:
    return [row.entity.identifier for row in review_list.rows if row.property("selected")]


def test_the_selected_entity_is_highlighted_in_the_queue(
    review_list: ReviewQueueList, scenario: PlumbersScenario
) -> None:
    # WHEN
    review_list.mark_selected(scenario.jean)

    # THEN
    assert selected_rows(review_list) == [scenario.jean, scenario.jean]


def test_selecting_the_same_entity_again_keeps_it_highlighted(
    review_list: ReviewQueueList, scenario: PlumbersScenario
) -> None:
    # GIVEN
    review_list.mark_selected(scenario.jean)

    # WHEN
    review_list.mark_selected(scenario.jean)

    # THEN
    assert selected_rows(review_list) == [scenario.jean, scenario.jean]


def test_the_selection_stays_highlighted_when_the_queue_is_shown_again(
    review_list: ReviewQueueList, queue: ReviewQueue, scenario: PlumbersScenario
) -> None:
    # GIVEN
    review_list.mark_selected(scenario.jean)

    # WHEN
    review_list.show_queue(queue)

    # THEN
    assert selected_rows(review_list) == [scenario.jean, scenario.jean]


def test_clearing_the_selection_removes_the_highlight(
    review_list: ReviewQueueList, scenario: PlumbersScenario
) -> None:
    # GIVEN
    review_list.mark_selected(scenario.jean)

    # WHEN
    review_list.mark_selected(None)

    # THEN
    assert selected_rows(review_list) == []


def lone_row(
    qtbot: QtBot,
    icon_factory: IconFactory,
    review_list: ReviewQueueList,
    scenario: PlumbersScenario,
) -> QueueRow:
    listed = row_of(review_list, scenario.acme)
    row = QueueRow(listed.entity, icon_factory.colours_provider)
    qtbot.addWidget(row)
    row.resize(320, 80)

    return row


def test_an_empty_queue_says_there_is_nothing_to_examine(review_list: ReviewQueueList) -> None:
    # WHEN
    review_list.show_queue(ReviewQueue((), (), ()))

    # THEN
    assert group_titles(review_list) == [
        "Aucun signal",
        "Homonymes à vérifier",
        "Gels des avoirs à vérifier",
        "Pistes non étendues",
    ]
    assert [label.text() for label in review_list.empty_labels] == [
        "Aucun rapprochement en attente",
        "Registre des gels non téléchargé\u00a0: mettez-le à jour dans la fenêtre Sources du "
        "menu Édition.",
        "Aucune piste à étendre",
    ]
    assert review_list.rows == []


def test_unavailable_signals_are_explained(review_list: ReviewQueueList) -> None:
    # WHEN
    review_list.show_queue(ReviewQueue((), (), (), "Le fichier signals.toml est invalide."))

    # THEN
    assert group_titles(review_list)[0] == "Signaux indisponibles"
    assert review_list.empty_labels[0].text() == "Le fichier signals.toml est invalide."


def test_the_score_of_a_row_is_exposed_as_its_value(
    review_list: ReviewQueueList, scenario: PlumbersScenario
) -> None:
    # WHEN
    row = next(row for row in review_list.rows if row.entity.identifier == scenario.acme)

    # THEN
    score = interface_of(row.score_label)
    assert score.role() is QAccessible.Role.StaticText
    assert score.text(QAccessible.Text.Name) == "Score"
    assert score.text(QAccessible.Text.Value) == "0,85"


def test_a_wide_row_keeps_its_score_beside_its_title(
    qtbot: QtBot,
    icon_factory: IconFactory,
    review_list: ReviewQueueList,
    scenario: PlumbersScenario,
) -> None:
    # GIVEN
    row = lone_row(qtbot, icon_factory, review_list, scenario)

    # WHEN
    row.show()

    # THEN
    assert row.corner is row.score_label
    assert row.corner_beside_title
    assert row.first_line.indexOf(row.score_label) >= 0


def test_a_narrow_row_moves_its_score_under_its_title(
    qtbot: QtBot,
    icon_factory: IconFactory,
    review_list: ReviewQueueList,
    scenario: PlumbersScenario,
) -> None:
    # GIVEN
    row = lone_row(qtbot, icon_factory, review_list, scenario)
    row.show()

    # WHEN
    row.resize(100, 120)

    # THEN
    qtbot.waitUntil(lambda: not row.corner_beside_title)
    assert row.corner_line.indexOf(row.score_label) == 0
    assert row.first_line.indexOf(row.score_label) == -1


def test_a_row_widened_again_moves_its_score_back_beside_its_title(
    qtbot: QtBot,
    icon_factory: IconFactory,
    review_list: ReviewQueueList,
    scenario: PlumbersScenario,
) -> None:
    # GIVEN
    row = lone_row(qtbot, icon_factory, review_list, scenario)
    row.show()
    row.resize(100, 120)
    qtbot.waitUntil(lambda: not row.corner_beside_title)

    # WHEN
    row.resize(320, 80)

    # THEN
    qtbot.waitUntil(lambda: row.corner_beside_title)
    assert row.first_line.indexOf(row.score_label) >= 0


def test_the_corner_of_a_lead_is_its_expand_button(
    review_list: ReviewQueueList, scenario: PlumbersScenario
) -> None:
    # WHEN
    lead = row_of(review_list, scenario.holding)

    # THEN
    assert lead.corner is review_list.expand_buttons[scenario.holding]


def without_lead(queue: ReviewQueue, identifier: str) -> ReviewQueue:
    leads = tuple(lead for lead in queue.leads if lead.identifier != identifier)

    return replace(queue, leads=leads)


def test_the_focus_stays_on_the_row_of_a_lead_being_expanded(
    review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    # GIVEN
    review_list.activateWindow()
    first = queue.leads[0].identifier
    review_list.expand_buttons[first].setFocus()

    # WHEN
    review_list.show_expanding({first})

    # THEN
    assert review_list.lead_rows[first].hasFocus()


def test_the_focus_goes_to_the_next_lead_once_a_lead_is_expanded(
    review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    # GIVEN
    review_list.activateWindow()
    first, second = queue.leads[0].identifier, queue.leads[1].identifier
    review_list.expand_buttons[first].setFocus()
    review_list.show_expanding({first})

    # WHEN
    review_list.show_queue(without_lead(queue, first))

    # THEN
    assert review_list.lead_rows[second].hasFocus()


def test_the_focus_goes_to_the_previous_lead_once_the_last_one_is_expanded(
    review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    # GIVEN
    review_list.activateWindow()
    last, previous = queue.leads[-1].identifier, queue.leads[-2].identifier
    review_list.expand_buttons[last].setFocus()

    # WHEN
    review_list.show_queue(without_lead(queue, last))

    # THEN
    assert review_list.expand_buttons[previous].hasFocus()


def test_the_focus_goes_to_the_next_row_once_a_homonym_is_decided(
    review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    # GIVEN
    review_list.activateWindow()
    sections = [row.section for row in review_list.rows]
    decided = sections.index("Homonymes à vérifier")
    review_list.decision_buttons[0].setFocus()

    # WHEN
    review_list.show_queue(replace(queue, homonyms=queue.homonyms[1:]))

    # THEN
    assert review_list.expand_buttons[review_list.rows[decided].entity.identifier].hasFocus()


def test_the_focus_stays_on_a_row_that_remains(
    review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    # GIVEN
    review_list.activateWindow()
    kept = queue.leads[-1].identifier
    review_list.lead_rows[kept].setFocus()

    # WHEN
    review_list.show_queue(without_lead(queue, queue.leads[0].identifier))

    # THEN
    assert review_list.lead_rows[kept].hasFocus()


def test_the_focus_goes_to_the_row_when_its_button_is_disabled(
    review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    # GIVEN
    review_list.activateWindow()
    lead = queue.leads[0].identifier
    review_list.expand_buttons[lead].setFocus()
    review_list.show_expanding({lead})

    # WHEN
    review_list.show_queue(queue)

    # THEN
    assert review_list.lead_rows[lead].hasFocus()


def test_the_focus_goes_to_the_column_once_it_is_empty(
    review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    # GIVEN
    review_list.activateWindow()
    review_list.rows[0].setFocus()

    # WHEN
    review_list.show_queue(ReviewQueue((), (), ()))

    # THEN
    assert review_list.hasFocus()


def test_a_queue_shown_without_the_focus_leaves_the_focus_alone(
    qtbot: QtBot, review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    # GIVEN
    review_list.activateWindow()
    review_list.rows[0].clearFocus()

    # WHEN
    review_list.show_queue(queue)

    # THEN
    assert QApplication.focusWidget() is None


def test_the_focus_goes_to_the_row_of_a_neighbour_that_is_expanding(
    review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    # GIVEN
    review_list.activateWindow()
    first, second = queue.leads[0].identifier, queue.leads[1].identifier
    review_list.show_expanding({second})
    review_list.expand_buttons[first].setFocus()

    # WHEN
    review_list.show_queue(without_lead(queue, first))

    # THEN
    assert review_list.lead_rows[second].hasFocus()


def test_the_focus_goes_to_the_row_of_a_neighbour_without_the_same_button(
    review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    # GIVEN
    review_list.activateWindow()
    review_list.decision_buttons[1].setFocus()

    # WHEN
    review_list.show_queue(replace(queue, homonyms=()))

    # THEN
    assert review_list.lead_rows[queue.leads[0].identifier].hasFocus()


@pytest.fixture
def freeze_queue(
    builder: InvestigationBuilder, scenario: PlumbersScenario, tmp_path: Path
) -> ReviewQueue:
    builder.person("Paul", "MARTIN")
    path = kept_register(
        tmp_path / "asset-freezes.sqlite",
        listed_person(90001, "MARTIN", "Paul"),
        listed_company(90002, "ACME PLOMBERIE"),
    )

    return review_queue(overview_of(builder.connection, None, register_path=path))


@pytest.fixture
def freeze_list(
    qtbot: QtBot, icon_factory: IconFactory, freeze_queue: ReviewQueue
) -> ReviewQueueList:
    review_list = ReviewQueueList(icon_factory.colours_provider)
    qtbot.addWidget(review_list)
    review_list.resize(320, 1200)
    review_list.show()
    review_list.show_queue(freeze_queue)

    return review_list


def freeze_rows(review_list: ReviewQueueList) -> list[QueueRow]:
    return [row for row in review_list.rows if row.section == "Gels des avoirs à vérifier"]


def test_a_freeze_row_shows_the_match_its_confidence_and_its_measure(
    freeze_list: ReviewQueueList, scenario: PlumbersScenario
) -> None:
    # WHEN
    person_row, company_row = freeze_rows(freeze_list)

    # THEN
    assert person_row.title_label.text() == "Paul MARTIN (1980-05) ↔ MARTIN Paul"
    assert person_row.accessibleName() == "Paul MARTIN (1980-05) ↔ MARTIN Paul, confiance probable"
    assert person_row.detail_label.text() == (
        "Même nom de famille · Mêmes prénoms · Même mois de naissance (05/1980) · "
        "Nationalité inconnue d'un côté · Mesure\u00a0: UE Régime fictif - R (UE) 2026/9000, "
        "depuis le 12/03/2026 · Fiche 90001 du registre"
    )
    assert company_row.entity.identifier == scenario.acme
    assert company_row.title_label.text() == "ACME PLOMBERIE ↔ ACME PLOMBERIE"
    assert company_row.accessibleName() == "ACME PLOMBERIE ↔ ACME PLOMBERIE, confiance faible"


def test_freeze_rows_offer_the_decisions_that_fit_a_person_or_a_company(
    freeze_list: ReviewQueueList,
) -> None:
    # WHEN
    texts = [button.text() for button in freeze_list.decision_buttons[-4:]]

    # THEN
    assert texts == [
        "Même personne",
        "Personne différente",
        "Même entreprise",
        "Entreprise différente",
    ]
    assert freeze_list.decision_buttons[-2].accessibleName() == (
        "Même entreprise\u00a0: ACME PLOMBERIE ↔ ACME PLOMBERIE"
    )


@pytest.mark.parametrize(
    ("position", "decision"),
    [(0, FreezeDecision.CONFIRMED), (1, FreezeDecision.SET_ASIDE)],
    ids=["confirmed", "set-aside"],
)
def test_each_decision_of_a_freeze_row_is_asked_for(
    qtbot: QtBot,
    freeze_list: ReviewQueueList,
    freeze_queue: ReviewQueue,
    position: int,
    decision: FreezeDecision,
) -> None:
    # GIVEN
    buttons = freeze_list.decision_buttons[-4:]

    # WHEN
    with qtbot.waitSignal(freeze_list.freeze_decision_requested) as decided:
        buttons[position].click()

    # THEN
    assert decided.args == [freeze_queue.freezes[0], decision]


def test_a_register_without_match_says_there_is_nothing_pending(
    review_list: ReviewQueueList, builder: InvestigationBuilder, tmp_path: Path
) -> None:
    # GIVEN
    path = kept_register(
        tmp_path / "asset-freezes.sqlite", listed_person(90001, "LEFÈVRE", "Anne")
    )

    # WHEN
    review_list.show_queue(review_queue(overview_of(builder.connection, None, register_path=path)))

    # THEN
    assert [label.text() for label in review_list.empty_labels] == [
        "Aucune correspondance en attente"
    ]


def test_a_row_of_an_association_names_it_as_such(
    qtbot: QtBot,
    icon_factory: IconFactory,
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
) -> None:
    # GIVEN
    builder.legal_category(scenario.acme, "9220")
    overview = overview_of(builder.connection, None)
    review_list = ReviewQueueList(icon_factory.colours_provider)
    qtbot.addWidget(review_list)

    # WHEN
    review_list.show_queue(review_queue(replace(overview, report=phoenix_report(scenario))))

    # THEN
    row = next(row for row in review_list.rows if row.entity.identifier == scenario.acme)
    assert row.accessibleName() == "ACME PLOMBERIE, association, score 0,85"


def test_a_freeze_row_of_an_association_offers_the_decisions_of_an_association(
    qtbot: QtBot,
    icon_factory: IconFactory,
    builder: InvestigationBuilder,
    scenario: PlumbersScenario,
    tmp_path: Path,
) -> None:
    # GIVEN
    builder.legal_category(scenario.acme, "9220")
    path = kept_register(
        tmp_path / "asset-freezes.sqlite", listed_company(90002, "ACME PLOMBERIE")
    )
    review_list = ReviewQueueList(icon_factory.colours_provider)
    qtbot.addWidget(review_list)

    # WHEN
    review_list.show_queue(review_queue(overview_of(builder.connection, None, register_path=path)))

    # THEN
    assert [button.text() for button in review_list.decision_buttons[-2:]] == [
        "Même association",
        "Association différente",
    ]
