from collections.abc import Callable
from datetime import date
from pathlib import Path

import httpx
import pytest
from PySide6.QtWidgets import QWidget
from pytestqt.qtbot import QtBot

from accessibility_checks import interactive_widgets_without_accessible_name
from fake_time import FakeTime
from freeze_registers import kept_register, listed_person
from investigation_builder import InvestigationBuilder
from lacis.collectors.environment import CollectionEnvironment
from lacis.collectors.fake_api import FakeApi
from lacis.collectors.fake_plumbers import FAKE_PLUMBERS_SCENARIO
from lacis.collectors.http_client import CollectorTiming
from lacis.collectors.rate_limiting import RateLimiters
from lacis.register_update import UNEXPECTED_UPDATE_MESSAGE, local_copy_at
from lacis.storage.asset_freezes import asset_freezes_path
from lacis.storage.investigations import InvestigationLibrary
from lacis.ui.main_window import MainWindow
from lacis.ui.review_queue import QueueRow
from lacis.ui.sources_dialog import SourcesController, SourcesDialog
from sample_investigation import INVESTIGATION_NAME

TODAY = date(2026, 12, 15)
Handler = Callable[[httpx.Request], httpx.Response]
FIRST_COPY_TEXT = "Copie locale publiée le 28/11/2026, il y a 17 jours\u00a0: 7 fiches."


def unavailable(request: httpx.Request) -> httpx.Response:
    return httpx.Response(503, request=request)


def broken(request: httpx.Request) -> httpx.Response:
    raise RuntimeError(request.url.path)


def environment_answering(handler: Handler) -> CollectionEnvironment:
    fake_time = FakeTime()

    return CollectionEnvironment(
        httpx.MockTransport(handler),
        timing=CollectorTiming(
            rate_limiters=RateLimiters(clock=fake_time.clock, sleep=fake_time.sleep),
            sleep=fake_time.sleep,
            monotonic=fake_time.clock,
        ),
    )


def demo() -> CollectionEnvironment:
    return environment_answering(FakeApi(FAKE_PLUMBERS_SCENARIO))


@pytest.fixture
def register_path(tmp_path: Path) -> Path:
    return tmp_path / "asset-freezes.sqlite"


@pytest.fixture
def owner(qtbot: QtBot) -> QWidget:
    widget = QWidget()
    qtbot.addWidget(widget)

    return widget


def controller_with(
    owner: QWidget, environment: CollectionEnvironment, register_path: Path
) -> SourcesController:
    controller = SourcesController(environment, lambda: register_path, lambda: TODAY, owner)
    controller.open(owner)

    return controller


def updated(qtbot: QtBot, controller: SourcesController) -> SourcesDialog:
    dialog = controller.dialog
    assert dialog is not None

    dialog.update_button.click()
    qtbot.waitUntil(lambda: controller.job is None)

    return dialog


def test_the_sources_say_when_no_copy_of_the_register_is_kept(
    owner: QWidget, register_path: Path
) -> None:
    # WHEN
    controller = controller_with(owner, demo(), register_path)

    # THEN
    dialog = controller.dialog
    assert dialog is not None
    assert dialog.windowTitle() == "Sources"
    assert dialog.copy_label.text() == (
        "Aucune copie locale\u00a0: mettez le registre à jour pour en télécharger une."
    )
    assert not dialog.download_label.isVisibleTo(dialog)
    assert not register_path.exists()
    assert interactive_widgets_without_accessible_name(dialog) == []


def test_an_update_downloads_the_register_and_shows_its_copy(
    qtbot: QtBot, owner: QWidget, register_path: Path
) -> None:
    # GIVEN
    controller = controller_with(owner, demo(), register_path)

    # WHEN
    dialog = updated(qtbot, controller)

    # THEN
    local_copy = local_copy_at(register_path)
    assert local_copy is not None
    assert dialog.copy_label.text() == FIRST_COPY_TEXT
    assert dialog.download_label.text().startswith("Téléchargée le ")
    assert dialog.download_label.toolTip() == local_copy.response.fingerprint
    assert dialog.status_label.text() == "Nouvelle publication du registre téléchargée."
    assert dialog.update_button.isEnabled()
    assert dialog.update_button.text() == "&Mettre à jour"


def test_an_unchanged_register_says_that_it_is_up_to_date(
    qtbot: QtBot, owner: QWidget, register_path: Path
) -> None:
    # GIVEN
    controller = controller_with(owner, demo(), register_path)
    updated(qtbot, controller)

    # WHEN
    dialog = updated(qtbot, controller)

    # THEN
    assert dialog.status_label.text() == (
        "Le registre est à jour\u00a0: aucune nouvelle publication."
    )


def test_a_failed_update_keeps_the_copy_and_says_how_old_it_is(
    qtbot: QtBot, owner: QWidget, register_path: Path
) -> None:
    # GIVEN
    updated(
        qtbot,
        controller_with(owner, demo(), register_path),
    )
    controller = controller_with(owner, environment_answering(unavailable), register_path)

    # WHEN
    dialog = updated(qtbot, controller)

    # THEN
    assert dialog.copy_label.text() == FIRST_COPY_TEXT
    assert dialog.status_label.text() == (
        "Le service Registre national des gels est momentanément indisponible (erreur 503). "
        "Réessayez plus tard. La copie locale du registre est conservée\u00a0: publiée le "
        "28/11/2026, il y a 17 jours."
    )


def test_an_unexpected_failure_points_to_the_log(
    qtbot: QtBot, owner: QWidget, register_path: Path
) -> None:
    # GIVEN
    controller = controller_with(owner, environment_answering(broken), register_path)

    # WHEN
    dialog = updated(qtbot, controller)

    # THEN
    assert dialog.status_label.text() == UNEXPECTED_UPDATE_MESSAGE
    assert dialog.update_button.isEnabled()


def test_an_update_already_running_is_not_started_again(
    qtbot: QtBot, owner: QWidget, register_path: Path
) -> None:
    # GIVEN
    controller = controller_with(owner, demo(), register_path)
    controller.start_update()
    job = controller.job

    # WHEN
    controller.start_update()

    # THEN
    assert controller.job is job
    dialog = controller.dialog
    assert dialog is not None
    assert not dialog.update_button.isEnabled()
    assert dialog.update_button.text() == "Mise à jour…"
    controller.stop()
    qtbot.waitUntil(lambda: controller.job is None)


def test_a_controller_without_window_follows_the_update_quietly(
    qtbot: QtBot, register_path: Path
) -> None:
    # GIVEN
    controller = SourcesController(
        demo(),
        lambda: register_path,
        lambda: TODAY,
    )

    # WHEN
    controller.start_update()
    controller.stop()
    qtbot.waitUntil(lambda: controller.job is None)

    # THEN
    assert local_copy_at(register_path) is not None
    controller.fail_update(UNEXPECTED_UPDATE_MESSAGE)
    assert controller.dialog is None


def test_the_edit_menu_opens_the_sources(qtbot: QtBot, window: MainWindow) -> None:
    # WHEN
    window.main_menu_bar.sources_action.trigger()

    # THEN
    dialog = window.sources.dialog
    assert dialog is not None
    qtbot.waitUntil(dialog.isVisible)
    dialog.reject()


def test_only_a_new_publication_tells_that_the_register_was_updated(
    qtbot: QtBot, owner: QWidget, register_path: Path
) -> None:
    # GIVEN
    controller = controller_with(owner, demo(), register_path)

    with qtbot.waitSignal(controller.register_updated):
        updated(qtbot, controller)

    # WHEN
    with qtbot.assertNotEmitted(controller.register_updated):
        updated(qtbot, controller)

    # THEN
    assert local_copy_at(register_path) is not None


def freeze_rows(window: MainWindow) -> list[QueueRow]:
    rows = window.investigation_page.queue_column.review_list.rows

    return [row for row in rows if row.section == "Gels des avoirs à vérifier"]


def listed_paul(qtbot: QtBot, window: MainWindow, library: InvestigationLibrary) -> str:
    with library.open(INVESTIGATION_NAME) as opened:
        paul = InvestigationBuilder(opened.connection).person("Paul", "MARTIN")
    window.refresh_overview()
    kept_register(asset_freezes_path(), listed_person(90001, "MARTIN", "Paul"))
    window.sources.register_updated.emit()
    qtbot.waitUntil(lambda: len(freeze_rows(window)) == 1)

    return paul


def test_a_new_register_is_compared_with_the_open_investigation(
    qtbot: QtBot, window: MainWindow, library: InvestigationLibrary
) -> None:
    # WHEN
    paul = listed_paul(qtbot, window, library)

    # THEN
    [row] = freeze_rows(window)
    assert row.entity.identifier == paul
    assert row.accessibleName() == "Paul MARTIN (1980-05) ↔ MARTIN Paul, confiance probable"


def test_a_decision_on_the_register_leaves_the_queue_and_can_be_undone(
    qtbot: QtBot, window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    listed_paul(qtbot, window, library)
    review_list = window.investigation_page.queue_column.review_list

    # WHEN
    review_list.decision_buttons[-2].click()
    qtbot.waitUntil(lambda: freeze_rows(window) == [])
    window.main_menu_bar.undo_action.trigger()

    # THEN
    qtbot.waitUntil(lambda: len(freeze_rows(window)) == 1)


def test_a_freeze_decision_withdrawn_from_the_sheet_returns_to_the_queue(
    qtbot: QtBot, window: MainWindow, library: InvestigationLibrary
) -> None:
    # GIVEN
    paul = listed_paul(qtbot, window, library)
    window.investigation_page.queue_column.review_list.decision_buttons[-2].click()
    qtbot.waitUntil(lambda: freeze_rows(window) == [])
    window.show_details(paul)
    sheet = window.investigation_page.details_panel.entity_sheet

    # WHEN
    sheet.freeze_rows[0].withdraw_button.click()

    # THEN
    qtbot.waitUntil(lambda: len(freeze_rows(window)) == 1)
