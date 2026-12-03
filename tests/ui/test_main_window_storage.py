import shutil
from collections.abc import Callable

import pytest

from lacis.storage.investigations import InvestigationLibrary, OpenInvestigation
from lacis.ui.investigation_access import FAILED
from lacis.ui.main_window import MainWindow
from lacis.ui.notifications import NotificationKind
from sample_investigation import INVESTIGATION_NAME, QUESTION


def question_of(opened: OpenInvestigation) -> str:
    return opened.investigation.question


def nothing(_opened: OpenInvestigation) -> None:
    return None


@pytest.mark.parametrize(
    ("action", "result"), [(question_of, QUESTION), (nothing, None)], ids=["question", "nothing"]
)
def test_an_action_runs_on_the_open_investigation_and_gives_its_result(
    window: MainWindow, action: Callable[[OpenInvestigation], object], result: object
) -> None:
    # WHEN
    given = window.on_current_investigation(action)

    # THEN
    assert given == result
    assert window.notification_area.notifications == []


def test_without_an_open_investigation_an_action_fails_quietly(window: MainWindow) -> None:
    # WHEN
    window.show_home()

    # THEN
    assert window.on_current_investigation(question_of) is FAILED
    assert window.notification_area.notifications == []


def test_an_action_on_a_vanished_investigation_fails_and_says_why(
    window: MainWindow, library: InvestigationLibrary
) -> None:
    # WHEN
    shutil.rmtree(library.directory_of(INVESTIGATION_NAME))

    # THEN
    assert window.on_current_investigation(question_of) is FAILED
    [notification] = window.notification_area.notifications
    assert notification.kind is NotificationKind.ERROR
    assert INVESTIGATION_NAME in notification.message
