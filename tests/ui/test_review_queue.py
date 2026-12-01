import sqlite3
from dataclasses import replace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from accessibility_checks import interface_of
from graph_scenario import PlumbersScenario, phoenix_report, plumbers_scenario
from investigation_builder import InvestigationBuilder
from lacis.design.icons import IconFactory
from lacis.overview import overview_of
from lacis.review import ReviewQueue, review_queue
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


def test_the_queue_shows_its_three_sections(
    review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    assert group_titles(review_list) == [
        "Schéma phénix · forte",
        "Homonymes à vérifier",
        "Pistes non étendues",
    ]
    assert [label.text() for label in review_list.group_labels] == [
        "SCHÉMA PHÉNIX · FORTE",
        "HOMONYMES À VÉRIFIER",
        "PISTES NON ÉTENDUES",
    ]
    assert [row.entity.identifier for row in review_list.rows] == queue_order(queue)


def test_a_signal_row_shows_the_entity_its_score_and_explanation(
    review_list: ReviewQueueList, scenario: PlumbersScenario
) -> None:
    row = next(row for row in review_list.rows if row.entity.identifier == scenario.acme)
    assert row.title_label.text() == "ACME PLOMBERIE"
    assert row.score_label.text() == "0,85"
    assert row.detail_label.text() == "Indice du signal sur DUPONT SERVICES"
    assert row.accessibleName() == "ACME PLOMBERIE, entreprise, score 0,85"
    assert row.accessibleDescription() == "Indice du signal sur DUPONT SERVICES"


def test_a_homonym_row_offers_both_decisions(
    qtbot: QtBot, review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    [entry] = queue.homonyms
    same, different = review_list.decision_buttons
    assert (same.text(), different.text()) == ("Même personne", "Personne différente")
    assert same.accessibleName() == f"Même personne\u00a0: {entry.title}"
    people = (entry.first.identifier, entry.second.identifier)
    labels = (entry.first.label, entry.second.label)
    with qtbot.waitSignal(review_list.decision_requested) as decided:
        same.click()
    assert decided.args == [people, labels, HomonymDecision.SAME_PERSON]
    with qtbot.waitSignal(review_list.decision_requested) as decided:
        different.click()
    assert decided.args == [people, labels, HomonymDecision.DIFFERENT_PERSON]
    row = next(row for row in review_list.rows if row.title_label.text() == entry.title)
    assert row.accessibleName() == f"{entry.title}, confiance probable"
    assert not row.score_label.isVisible()


def test_a_lead_row_offers_to_expand_it(
    qtbot: QtBot, review_list: ReviewQueueList, scenario: PlumbersScenario
) -> None:
    button = review_list.expand_buttons[scenario.holding]
    assert button.text() == "Étendre"
    assert button.accessibleName() == "Étendre HOLDING DUPONT"
    with qtbot.waitSignal(review_list.expansion_requested) as requested:
        button.click()
    assert requested.args == [scenario.holding, "HOLDING DUPONT"]


def test_a_running_expansion_disables_its_button_until_it_ends(
    review_list: ReviewQueueList, queue: ReviewQueue, scenario: PlumbersScenario
) -> None:
    review_list.show_expanding({scenario.holding})
    button = review_list.expand_buttons[scenario.holding]
    assert (button.isEnabled(), button.text()) == (False, "Extension…")
    review_list.show_queue(queue)
    assert not review_list.expand_buttons[scenario.holding].isEnabled()
    review_list.show_expanding(set())
    assert review_list.expand_buttons[scenario.holding].isEnabled()


def test_choosing_a_row_with_the_mouse_or_the_keyboard_tells_who_listens(
    qtbot: QtBot, review_list: ReviewQueueList, scenario: PlumbersScenario
) -> None:
    row = next(row for row in review_list.rows if row.entity.identifier == scenario.acme)
    with qtbot.waitSignal(review_list.entity_chosen) as chosen:
        QTest.mouseClick(row, Qt.MouseButton.LeftButton)
    assert chosen.args == [scenario.acme]
    for key in (Qt.Key.Key_Return, Qt.Key.Key_Space):
        with qtbot.waitSignal(review_list.entity_chosen) as chosen:
            QTest.keyClick(row, key)
        assert chosen.args == [scenario.acme]
    with qtbot.assertNotEmitted(review_list.entity_chosen, wait=10):
        QTest.keyClick(row, Qt.Key.Key_A)
        QTest.mouseClick(row, Qt.MouseButton.RightButton)
    assert row.focusPolicy() & Qt.FocusPolicy.TabFocus


def test_the_selected_entity_is_highlighted_in_the_queue(
    review_list: ReviewQueueList, queue: ReviewQueue, scenario: PlumbersScenario
) -> None:
    review_list.mark_selected(scenario.jean)
    selected = [row.entity.identifier for row in review_list.rows if row.property("selected")]
    assert selected == [scenario.jean, scenario.jean]
    review_list.mark_selected(scenario.jean)
    review_list.show_queue(queue)
    assert [row.entity.identifier for row in review_list.rows if row.property("selected")] == [
        scenario.jean,
        scenario.jean,
    ]
    review_list.mark_selected(None)
    assert not any(row.property("selected") for row in review_list.rows)


def test_an_empty_queue_says_there_is_nothing_to_examine(review_list: ReviewQueueList) -> None:
    review_list.show_queue(ReviewQueue((), (), ()))
    assert group_titles(review_list) == [
        "Aucun signal",
        "Homonymes à vérifier",
        "Pistes non étendues",
    ]
    assert [label.text() for label in review_list.empty_labels] == [
        "Aucun rapprochement en attente",
        "Aucune piste à étendre",
    ]
    assert review_list.rows == []


def test_unavailable_signals_are_explained(review_list: ReviewQueueList) -> None:
    review_list.show_queue(ReviewQueue((), (), (), "Le fichier signals.toml est invalide."))
    assert group_titles(review_list)[0] == "Signaux indisponibles"
    assert review_list.empty_labels[0].text() == "Le fichier signals.toml est invalide."


def test_the_score_of_a_row_is_exposed_as_its_value(
    review_list: ReviewQueueList, scenario: PlumbersScenario
) -> None:
    row = next(row for row in review_list.rows if row.entity.identifier == scenario.acme)
    score = interface_of(row.score_label)
    assert score.role() is QAccessible.Role.StaticText
    assert score.text(QAccessible.Text.Name) == "Score"
    assert score.text(QAccessible.Text.Value) == "0,85"


def test_a_narrow_row_moves_its_score_or_button_under_its_title(
    qtbot: QtBot,
    icon_factory: IconFactory,
    review_list: ReviewQueueList,
    scenario: PlumbersScenario,
) -> None:
    listed = next(row for row in review_list.rows if row.entity.identifier == scenario.acme)
    row = QueueRow(listed.entity, icon_factory.colours_provider)
    qtbot.addWidget(row)
    row.resize(320, 80)
    row.show()
    assert row.corner is row.score_label
    assert row.corner_beside_title
    assert row.first_line.indexOf(row.score_label) >= 0
    row.resize(100, 120)
    qtbot.waitUntil(lambda: not row.corner_beside_title)
    assert row.corner_line.indexOf(row.score_label) == 0
    assert row.first_line.indexOf(row.score_label) == -1
    row.resize(320, 80)
    qtbot.waitUntil(lambda: row.corner_beside_title)
    lead = next(row for row in review_list.rows if row.entity.identifier == scenario.holding)
    assert lead.corner is review_list.expand_buttons[scenario.holding]


def without_lead(queue: ReviewQueue, identifier: str) -> ReviewQueue:
    leads = tuple(lead for lead in queue.leads if lead.identifier != identifier)
    return replace(queue, leads=leads)


def test_the_focus_goes_to_the_next_lead_once_a_lead_is_expanded(
    review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    review_list.activateWindow()
    first, second = queue.leads[0].identifier, queue.leads[1].identifier
    review_list.expand_buttons[first].setFocus()
    review_list.show_expanding({first})
    assert review_list.lead_rows[first].hasFocus()
    review_list.show_queue(without_lead(queue, first))
    assert review_list.lead_rows[second].hasFocus()


def test_the_focus_goes_to_the_previous_lead_once_the_last_one_is_expanded(
    review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    review_list.activateWindow()
    last, previous = queue.leads[-1].identifier, queue.leads[-2].identifier
    review_list.expand_buttons[last].setFocus()
    review_list.show_queue(without_lead(queue, last))
    assert review_list.expand_buttons[previous].hasFocus()


def test_the_focus_goes_to_the_next_row_once_a_homonym_is_decided(
    review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    review_list.activateWindow()
    sections = [row.section for row in review_list.rows]
    decided = sections.index("Homonymes à vérifier")
    review_list.decision_buttons[0].setFocus()
    review_list.show_queue(replace(queue, homonyms=queue.homonyms[1:]))
    assert review_list.expand_buttons[review_list.rows[decided].entity.identifier].hasFocus()


def test_the_focus_stays_on_a_row_that_remains(
    review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    review_list.activateWindow()
    kept = queue.leads[-1].identifier
    review_list.lead_rows[kept].setFocus()
    review_list.show_queue(without_lead(queue, queue.leads[0].identifier))
    assert review_list.lead_rows[kept].hasFocus()


def test_the_focus_goes_to_the_row_when_its_button_is_disabled(
    review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    review_list.activateWindow()
    lead = queue.leads[0].identifier
    review_list.expand_buttons[lead].setFocus()
    review_list.show_expanding({lead})
    review_list.show_queue(queue)
    assert review_list.lead_rows[lead].hasFocus()


def test_the_focus_goes_to_the_column_once_it_is_empty(
    review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    review_list.activateWindow()
    review_list.rows[0].setFocus()
    review_list.show_queue(ReviewQueue((), (), ()))
    assert review_list.hasFocus()


def test_a_queue_shown_without_the_focus_leaves_the_focus_alone(
    qtbot: QtBot, review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    review_list.activateWindow()
    review_list.rows[0].clearFocus()
    review_list.show_queue(queue)
    assert QApplication.focusWidget() is None


def test_the_focus_goes_to_the_row_of_a_neighbour_that_is_expanding(
    review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    review_list.activateWindow()
    first, second = queue.leads[0].identifier, queue.leads[1].identifier
    review_list.show_expanding({second})
    review_list.expand_buttons[first].setFocus()
    review_list.show_queue(without_lead(queue, first))
    assert review_list.lead_rows[second].hasFocus()


def test_the_focus_goes_to_the_row_of_a_neighbour_without_the_same_button(
    review_list: ReviewQueueList, queue: ReviewQueue
) -> None:
    review_list.activateWindow()
    review_list.decision_buttons[1].setFocus()
    review_list.show_queue(replace(queue, homonyms=()))
    assert review_list.lead_rows[queue.leads[0].identifier].hasFocus()
