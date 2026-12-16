import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from fake_time import FakeTime
from freeze_registers import kept_register, listed_person
from investigation_builder import InvestigationBuilder
from lacis.collectors.company_register import CompanySearchPage
from lacis.collectors.environment import demo_collection_environment
from lacis.collectors.http_client import CollectorTiming
from lacis.collectors.rate_limiting import RateLimiters
from lacis.design.theme_controller import ThemeController
from lacis.graph.background import (
    CollectionSettings,
    add_company_job,
    investigation_lock,
    search_job,
)
from lacis.graph.progress import ExpansionProgress
from lacis.overview import read_overview
from lacis.review import FreezeEntry, RunningCollection, review_queue
from lacis.storage.freeze_decisions import FreezeDecision, FreezeDecisionStore
from lacis.storage.graph_store import GraphStore
from lacis.storage.homonym_decisions import HomonymDecision, HomonymDecisionStore
from lacis.storage.investigations import InvestigationLibrary
from lacis.ui.help_menu import HelpMenu
from lacis.ui.menu_bar import MainMenuBar
from lacis.ui.notifications import NotificationKind
from lacis.ui.review_actions import ReviewActions, decision_message, failure_message
from lacis.ui.theme_menu import ThemeMenu
from sample_investigation import INVESTIGATION_NAME

WAIT_MILLISECONDS = 10_000
LABELS = ("Jean DUPONT", "Jean Pierre DUPONT")
WITHDRAWAL_TEXT = (
    "Décision retirée\u00a0: Jean DUPONT et Jean Pierre DUPONT reviennent parmi les "
    "homonymes à vérifier. Ctrl+Z pour annuler."
)

type Notified = list[tuple[str, NotificationKind]]


@pytest.fixture
def collection_settings(library: InvestigationLibrary) -> CollectionSettings:
    fake_time = FakeTime()

    return CollectionSettings(
        library,
        INVESTIGATION_NAME,
        demo_collection_environment(),
        CollectorTiming(
            rate_limiters=RateLimiters(clock=fake_time.clock, sleep=fake_time.sleep),
            sleep=fake_time.sleep,
            monotonic=fake_time.clock,
        ),
    )


@pytest.fixture
def menu_bar(qtbot: QtBot, theme_controller: ThemeController) -> MainMenuBar:
    menu_bar = MainMenuBar(ThemeMenu(theme_controller), HelpMenu())
    qtbot.addWidget(menu_bar)

    return menu_bar


@pytest.fixture
def notified() -> Notified:
    return []


@pytest.fixture
def actions(
    menu_bar: MainMenuBar, collection_settings: CollectionSettings, notified: Notified
) -> Iterator[ReviewActions]:
    actions = ReviewActions(menu_bar, lambda message, kind: notified.append((message, kind)))
    actions.start(collection_settings)
    yield actions
    actions.stop()


@pytest.fixture
def people(library: InvestigationLibrary) -> tuple[str, str]:
    with library.open(INVESTIGATION_NAME) as opened:
        builder = InvestigationBuilder(opened.connection)

        return builder.person("Jean", "DUPONT"), builder.person("Jean Pierre", "DUPONT")


def decision_of(library: InvestigationLibrary, people: tuple[str, str]) -> HomonymDecision | None:
    with library.open(INVESTIGATION_NAME) as opened:
        recorded = HomonymDecisionStore(opened.connection).decision_between(*people)

    return None if recorded is None else recorded.decision


def test_a_decision_is_recorded_and_announced(
    qtbot: QtBot,
    actions: ReviewActions,
    library: InvestigationLibrary,
    people: tuple[str, str],
    notified: Notified,
) -> None:
    # WHEN
    with qtbot.waitSignal(actions.changed):
        actions.decide(people, LABELS, HomonymDecision.SAME_PERSON)

    # THEN
    assert decision_of(library, people) is HomonymDecision.SAME_PERSON
    assert notified == [
        (
            "Jean DUPONT et Jean Pierre DUPONT\u00a0: même personne. Ctrl+Z pour annuler.",
            NotificationKind.SUCCESS,
        )
    ]
    assert actions.menu_bar.undo_action.isEnabled()
    assert actions.menu_bar.undo_action.text() == "&Annuler la décision d'homonyme"


def test_a_decision_can_be_undone(
    qtbot: QtBot, actions: ReviewActions, library: InvestigationLibrary, people: tuple[str, str]
) -> None:
    # GIVEN
    with qtbot.waitSignal(actions.changed):
        actions.decide(people, LABELS, HomonymDecision.SAME_PERSON)

    # WHEN
    with qtbot.waitSignal(actions.changed):
        actions.menu_bar.undo_action.trigger()

    # THEN
    assert decision_of(library, people) is None


def test_an_undone_decision_can_be_redone(
    qtbot: QtBot, actions: ReviewActions, library: InvestigationLibrary, people: tuple[str, str]
) -> None:
    # GIVEN
    with qtbot.waitSignal(actions.changed):
        actions.decide(people, LABELS, HomonymDecision.SAME_PERSON)
    actions.menu_bar.undo_action.trigger()

    # WHEN
    actions.menu_bar.redo_action.trigger()

    # THEN
    assert decision_of(library, people) is HomonymDecision.SAME_PERSON


def stopped_actions(menu_bar: MainMenuBar) -> ReviewActions:
    return ReviewActions(menu_bar, lambda message, kind: None)


def test_a_failed_decision_is_reported_and_not_recorded(
    actions: ReviewActions,
    menu_bar: MainMenuBar,
    library: InvestigationLibrary,
    people: tuple[str, str],
    notified: Notified,
) -> None:
    # GIVEN
    library.rename(INVESTIGATION_NAME, "ailleurs")

    # WHEN
    actions.decide(people, ("Jean", "Jean Pierre"), HomonymDecision.DIFFERENT_PERSON)

    # THEN
    assert notified == [
        (f"L'enquête «\u00a0{INVESTIGATION_NAME}\u00a0» est introuvable.", NotificationKind.ERROR)
    ]
    assert not menu_bar.undo_action.isEnabled()


def test_an_undo_that_fails_is_reported(
    actions: ReviewActions,
    menu_bar: MainMenuBar,
    library: InvestigationLibrary,
    people: tuple[str, str],
    notified: Notified,
) -> None:
    # GIVEN
    actions.decide(people, ("Jean", "Jean Pierre"), HomonymDecision.SAME_PERSON)
    library.rename(INVESTIGATION_NAME, "ailleurs")

    # WHEN
    menu_bar.undo_action.trigger()

    # THEN
    assert notified[-1] == (
        f"L'enquête «\u00a0{INVESTIGATION_NAME}\u00a0» est introuvable.",
        NotificationKind.ERROR,
    )


def test_nothing_is_decided_once_stopped(
    menu_bar: MainMenuBar, people: tuple[str, str], library: InvestigationLibrary
) -> None:
    # GIVEN
    actions = stopped_actions(menu_bar)

    # WHEN
    actions.decide(people, ("Jean", "Jean Pierre"), HomonymDecision.SAME_PERSON)

    # THEN
    assert decision_of(library, people) is None


def test_nothing_is_expanded_once_stopped(menu_bar: MainMenuBar) -> None:
    # GIVEN
    actions = stopped_actions(menu_bar)

    # WHEN
    actions.expand("company:111111111", "ACME PLOMBERIE")

    # THEN
    assert actions.expansions == {}


def test_stopping_actions_already_stopped_changes_nothing(menu_bar: MainMenuBar) -> None:
    # GIVEN
    actions = stopped_actions(menu_bar)

    # WHEN
    actions.stop()

    # THEN
    assert actions.expansions == {}


def record_the_same_person(library: InvestigationLibrary, people: tuple[str, str]) -> None:
    with library.open(INVESTIGATION_NAME) as opened:
        HomonymDecisionStore(opened.connection).record(*people, HomonymDecision.SAME_PERSON)


def test_a_decision_of_an_earlier_session_can_be_withdrawn(
    qtbot: QtBot,
    actions: ReviewActions,
    library: InvestigationLibrary,
    people: tuple[str, str],
    notified: Notified,
) -> None:
    # GIVEN
    record_the_same_person(library, people)

    # WHEN
    with qtbot.waitSignal(actions.changed):
        actions.withdraw(people, LABELS)

    # THEN
    assert decision_of(library, people) is None
    assert notified == [(WITHDRAWAL_TEXT, NotificationKind.SUCCESS)]
    assert actions.menu_bar.undo_action.text() == ("&Annuler le retrait de la décision d'homonyme")


def test_a_withdrawn_decision_can_be_restored(
    qtbot: QtBot, actions: ReviewActions, library: InvestigationLibrary, people: tuple[str, str]
) -> None:
    # GIVEN
    record_the_same_person(library, people)

    with qtbot.waitSignal(actions.changed):
        actions.withdraw(people, LABELS)

    # WHEN
    with qtbot.waitSignal(actions.changed):
        actions.menu_bar.undo_action.trigger()

    # THEN
    assert decision_of(library, people) is HomonymDecision.SAME_PERSON


def test_a_restored_decision_can_be_withdrawn_again(
    qtbot: QtBot, actions: ReviewActions, library: InvestigationLibrary, people: tuple[str, str]
) -> None:
    # GIVEN
    record_the_same_person(library, people)

    with qtbot.waitSignal(actions.changed):
        actions.withdraw(people, LABELS)
    actions.menu_bar.undo_action.trigger()

    # WHEN
    actions.menu_bar.redo_action.trigger()

    # THEN
    assert decision_of(library, people) is None


def test_withdrawing_a_decision_that_is_gone_is_reported(
    actions: ReviewActions,
    menu_bar: MainMenuBar,
    people: tuple[str, str],
    notified: Notified,
) -> None:
    # WHEN
    actions.withdraw(people, ("Jean", "Jean Pierre"))

    # THEN
    assert notified == [
        ("Aucune décision n'a été prise sur ces deux personnes.", NotificationKind.ERROR)
    ]
    assert not menu_bar.undo_action.isEnabled()


def test_nothing_is_withdrawn_once_stopped(
    menu_bar: MainMenuBar, people: tuple[str, str], library: InvestigationLibrary
) -> None:
    # GIVEN
    record_the_same_person(library, people)
    actions = stopped_actions(menu_bar)

    # WHEN
    actions.withdraw(people, ("Jean", "Jean Pierre"))

    # THEN
    assert decision_of(library, people) is HomonymDecision.SAME_PERSON


def add_acme(qtbot: QtBot, collection_settings: CollectionSettings) -> None:
    search = search_job(collection_settings, "111111111")

    with qtbot.waitSignal(search.succeeded, timeout=WAIT_MILLISECONDS) as found:
        search.start()
    search.wait()
    [page] = found.args
    assert isinstance(page, CompanySearchPage)
    adding = add_company_job(collection_settings, page.companies[0], page.response)

    with qtbot.waitSignal(adding.succeeded, timeout=WAIT_MILLISECONDS):
        adding.start()
    adding.wait()


def test_an_expansion_runs_in_the_background_and_reports_what_it_found(
    qtbot: QtBot,
    actions: ReviewActions,
    collection_settings: CollectionSettings,
    library: InvestigationLibrary,
    notified: Notified,
) -> None:
    # GIVEN
    add_acme(qtbot, collection_settings)
    expanding: list[set[str]] = []
    actions.expanding_changed.connect(expanding.append)

    # WHEN
    with qtbot.waitSignal(actions.changed, timeout=WAIT_MILLISECONDS):
        actions.expand("company:111111111", "ACME PLOMBERIE")
        actions.expand("company:111111111", "ACME PLOMBERIE")

    # THEN
    assert expanding == [{"company:111111111"}, set()]
    assert notified[0] == ("Extension de ACME PLOMBERIE en cours…", NotificationKind.INFORMATION)
    message, kind = notified[1]
    assert kind is NotificationKind.SUCCESS
    assert message.startswith("Extension de ACME PLOMBERIE terminée\u00a0: ")

    with library.open(INVESTIGATION_NAME) as opened:
        assert len(GraphStore(opened.connection).entities()) > 1


def test_a_failed_expansion_is_reported(
    qtbot: QtBot, actions: ReviewActions, notified: Notified
) -> None:
    # WHEN
    with qtbot.waitSignal(actions.changed, timeout=WAIT_MILLISECONDS):
        actions.expand("company:999999999", "INCONNUE")

    # THEN
    assert notified[-1] == (
        "Cette entité n'est pas dans l'enquête ou ne peut pas être étendue.",
        NotificationKind.ERROR,
    )


def test_leaving_cancels_the_running_expansions(
    qtbot: QtBot, actions: ReviewActions, collection_settings: CollectionSettings
) -> None:
    # GIVEN
    add_acme(qtbot, collection_settings)
    actions.expand("company:111111111", "ACME PLOMBERIE")
    job = actions.expansions["company:111111111"]

    # WHEN
    actions.stop()

    # THEN
    assert actions.expansions == {}
    assert not job.is_running()


@pytest.mark.parametrize(
    "late_news",
    [
        lambda actions: actions.finish_collection("company:111111111", None, str),
        lambda actions: actions.finish_cancelled("company:111111111", None, str),
        lambda actions: actions.fail_expansion("company:111111111", "Problème"),
        lambda actions: actions.follow_progress("company:111111111", ExpansionProgress(1, 0)),
        lambda actions: actions.cancel("company:111111111"),
    ],
    ids=["finished", "cancelled", "failed", "progress", "cancel"],
)
def test_late_news_of_a_cancelled_expansion_is_ignored(
    qtbot: QtBot,
    actions: ReviewActions,
    collection_settings: CollectionSettings,
    notified: Notified,
    late_news: Callable[[ReviewActions], None],
) -> None:
    # GIVEN
    add_acme(qtbot, collection_settings)
    actions.expand("company:111111111", "ACME PLOMBERIE")
    actions.stop()
    notified.clear()
    changes: list[bool] = []
    actions.changed.connect(lambda: changes.append(True))

    # WHEN
    late_news(actions)

    # THEN
    assert notified == []
    assert changes == []


def test_the_message_of_a_decision_names_both_people_and_the_decision() -> None:
    # WHEN
    message = decision_message("Marie", "Marie Claire", HomonymDecision.DIFFERENT_PERSON)

    # THEN
    assert message == "Marie et Marie Claire\u00a0: personnes différentes. Ctrl+Z pour annuler."


@pytest.mark.parametrize(
    ("problem", "expected"),
    [
        (ValueError("Problème"), "Problème"),
        (sqlite3.DatabaseError(), "La base de données de cette enquête est illisible."),
    ],
    ids=["explained", "database"],
)
def test_the_message_of_a_failure_explains_it(problem: Exception, expected: str) -> None:
    # WHEN
    message = failure_message(problem)

    # THEN
    assert message == expected


def test_the_notices_of_a_company_are_refreshed_in_the_background(
    qtbot: QtBot,
    actions: ReviewActions,
    collection_settings: CollectionSettings,
    notified: Notified,
) -> None:
    # GIVEN
    add_acme(qtbot, collection_settings)

    # WHEN
    with qtbot.waitSignal(actions.changed, timeout=WAIT_MILLISECONDS):
        actions.refresh_notices("company:111111111", "ACME PLOMBERIE")

    # THEN
    assert notified[0] == (
        "Rafraîchissement des annonces de ACME PLOMBERIE en cours…",
        NotificationKind.INFORMATION,
    )
    message, kind = notified[1]
    assert kind is NotificationKind.SUCCESS
    assert message.startswith("Annonces de ACME PLOMBERIE rafraîchies\u00a0: ")


def test_nothing_is_refreshed_once_stopped(menu_bar: MainMenuBar) -> None:
    # GIVEN
    actions = stopped_actions(menu_bar)

    # WHEN
    actions.refresh_notices("company:111111111", "ACME PLOMBERIE")

    # THEN
    assert actions.expansions == {}


def test_the_progress_of_an_expansion_is_published_until_it_ends(
    qtbot: QtBot,
    actions: ReviewActions,
    collection_settings: CollectionSettings,
) -> None:
    # GIVEN
    add_acme(qtbot, collection_settings)
    published: list[tuple[RunningCollection, ...]] = []
    actions.collections_changed.connect(published.append)

    # WHEN
    with qtbot.waitSignal(actions.changed, timeout=WAIT_MILLISECONDS):
        actions.expand("company:111111111", "ACME PLOMBERIE")

    # THEN
    first = published[0]
    assert [collection.title for collection in first] == ["Extension de ACME PLOMBERIE"]
    assert first[0].status_text == "Démarrage…"
    requests = [running[0].progress.requests_made for running in published[1:-1] if running]
    assert requests
    assert requests == sorted(requests)
    assert requests[-1] > 0
    assert published[-1] == ()


def test_a_cancelled_expansion_is_reported_as_such(
    qtbot: QtBot,
    actions: ReviewActions,
    collection_settings: CollectionSettings,
    notified: Notified,
) -> None:
    # GIVEN
    add_acme(qtbot, collection_settings)
    published: list[tuple[RunningCollection, ...]] = []
    actions.collections_changed.connect(published.append)
    lock = investigation_lock(collection_settings)
    lock.acquire()

    # WHEN
    try:
        actions.expand("company:111111111", "ACME PLOMBERIE")

        with qtbot.waitSignal(actions.changed, timeout=WAIT_MILLISECONDS):
            actions.cancel("company:111111111")
            cancelling = published[-1][0]
    finally:
        lock.release()

    # THEN
    assert cancelling.cancelling
    assert cancelling.status_text == "Annulation en cours…"
    assert actions.expansions == {}
    assert published[-1] == ()
    assert notified[-1] == (
        "Extension de ACME PLOMBERIE annulée\u00a0: rien n'a été ajouté",
        NotificationKind.INFORMATION,
    )


def test_a_cancelled_refresh_is_reported_as_such(
    qtbot: QtBot,
    actions: ReviewActions,
    collection_settings: CollectionSettings,
    notified: Notified,
) -> None:
    # GIVEN
    add_acme(qtbot, collection_settings)
    lock = investigation_lock(collection_settings)
    lock.acquire()

    # WHEN
    try:
        actions.refresh_notices("company:111111111", "ACME PLOMBERIE")

        with qtbot.waitSignal(actions.changed, timeout=WAIT_MILLISECONDS):
            actions.cancel("company:111111111")
    finally:
        lock.release()

    # THEN
    assert notified[-1] == (
        "Rafraîchissement des annonces de ACME PLOMBERIE annulé",
        NotificationKind.INFORMATION,
    )


@pytest.fixture
def paul_entry(library: InvestigationLibrary, tmp_path: Path) -> FreezeEntry:
    with library.open(INVESTIGATION_NAME) as opened:
        InvestigationBuilder(opened.connection).person("Paul", "MARTIN")
    path = kept_register(tmp_path / "asset-freezes.sqlite", listed_person(90001, "MARTIN", "Paul"))
    [entry] = review_queue(read_overview(library, INVESTIGATION_NAME, register_path=path)).freezes

    return entry


def freeze_decision_of(library: InvestigationLibrary, entry: FreezeEntry) -> FreezeDecision | None:
    with library.open(INVESTIGATION_NAME) as opened:
        store = FreezeDecisionStore(opened.connection)
        recorded = store.decision_on(entry.entity.identifier, entry.record.identifier)

    return None if recorded is None else recorded.decision


@pytest.mark.parametrize(
    "decided",
    [
        (FreezeDecision.CONFIRMED, "correspondance confirmée"),
        (FreezeDecision.SET_ASIDE, "correspondance écartée"),
    ],
)
def test_a_freeze_decision_is_recorded_and_announced(
    qtbot: QtBot,
    actions: ReviewActions,
    paul_entry: FreezeEntry,
    notified: Notified,
    decided: tuple[FreezeDecision, str],
) -> None:
    # GIVEN
    decision, text = decided

    # WHEN
    with qtbot.waitSignal(actions.changed):
        actions.decide_freeze(paul_entry, decision)

    # THEN
    assert actions.settings is not None
    assert freeze_decision_of(actions.settings.library, paul_entry) is decision
    assert notified == [
        (
            f"Paul MARTIN (1980-05)\u00a0: {text} avec la fiche 90001 du registre des gels. "
            "Ctrl+Z pour annuler.",
            NotificationKind.SUCCESS,
        )
    ]
    assert actions.menu_bar.undo_action.text() == "&Annuler la décision sur le registre des gels"


def test_a_freeze_decision_can_be_undone(
    qtbot: QtBot, actions: ReviewActions, library: InvestigationLibrary, paul_entry: FreezeEntry
) -> None:
    # GIVEN
    with qtbot.waitSignal(actions.changed):
        actions.decide_freeze(paul_entry, FreezeDecision.CONFIRMED)

    # WHEN
    with qtbot.waitSignal(actions.changed):
        actions.menu_bar.undo_action.trigger()

    # THEN
    assert freeze_decision_of(library, paul_entry) is None


def test_no_freeze_decision_is_taken_once_stopped(
    menu_bar: MainMenuBar, library: InvestigationLibrary, paul_entry: FreezeEntry
) -> None:
    # GIVEN
    actions = stopped_actions(menu_bar)

    # WHEN
    actions.decide_freeze(paul_entry, FreezeDecision.CONFIRMED)

    # THEN
    assert freeze_decision_of(library, paul_entry) is None


def test_a_freeze_decision_can_be_withdrawn_and_brought_back(
    qtbot: QtBot,
    actions: ReviewActions,
    library: InvestigationLibrary,
    paul_entry: FreezeEntry,
    notified: Notified,
) -> None:
    # GIVEN
    actions.decide_freeze(paul_entry, FreezeDecision.CONFIRMED)

    # WHEN
    with qtbot.waitSignal(actions.changed):
        actions.withdraw_freeze(paul_entry.entity.identifier, 90001, "Paul MARTIN")
    withdrawn = freeze_decision_of(library, paul_entry)
    actions.menu_bar.undo_action.trigger()

    # THEN
    assert withdrawn is None
    assert freeze_decision_of(library, paul_entry) is FreezeDecision.CONFIRMED
    assert notified[-1] == (
        "Décision retirée\u00a0: Paul MARTIN et la fiche 90001 du registre des gels reviennent "
        "parmi les gels à vérifier. Ctrl+Z pour annuler.",
        NotificationKind.SUCCESS,
    )


def test_withdrawing_a_freeze_decision_never_taken_is_reported(
    actions: ReviewActions, paul_entry: FreezeEntry, notified: Notified
) -> None:
    # WHEN
    actions.withdraw_freeze(paul_entry.entity.identifier, 90001, "Paul MARTIN")

    # THEN
    assert notified == [
        (
            "Aucune décision n'a été prise sur cette fiche du registre des gels.",
            NotificationKind.ERROR,
        )
    ]


def test_no_freeze_decision_is_withdrawn_once_stopped(
    menu_bar: MainMenuBar, paul_entry: FreezeEntry
) -> None:
    # GIVEN
    actions = stopped_actions(menu_bar)

    # WHEN
    actions.withdraw_freeze(paul_entry.entity.identifier, 90001, "Paul MARTIN")

    # THEN
    assert actions.history.count() == 0
