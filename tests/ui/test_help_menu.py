import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence
from pytestqt.qtbot import QtBot

from lacis.ui.help_menu import REPORT_PROBLEM_ACTION_TEXT, HelpMenu


@pytest.fixture
def opened_urls(monkeypatch: pytest.MonkeyPatch) -> list[QUrl]:
    urls: list[QUrl] = []
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(urls.append))

    return urls


def test_the_help_menu_lists_documentation_shortcuts_problem_reporting_and_about(
    qtbot: QtBot,
) -> None:
    # WHEN
    help_menu = HelpMenu()
    qtbot.addWidget(help_menu)

    # THEN
    assert help_menu.title() == "Ai&de"
    assert [action.text() for action in help_menu.actions()] == [
        "&Documentation",
        "&Raccourcis clavier",
        "&Signaler un problème…",
        "",
        "À &propos de Lacis",
    ]
    assert help_menu.actions()[3].isSeparator()
    assert help_menu.shortcuts_action.shortcut() == QKeySequence("Ctrl+/")


def test_f1_is_the_shortcut_of_the_documentation(qtbot: QtBot) -> None:
    # GIVEN
    help_menu = HelpMenu()
    qtbot.addWidget(help_menu)

    # WHEN
    shortcut = help_menu.documentation_action.shortcut()

    # THEN
    assert shortcut == QKeySequence("F1")


def test_the_documentation_opens_the_user_guide_of_the_website(
    qtbot: QtBot, opened_urls: list[QUrl]
) -> None:
    # GIVEN
    help_menu = HelpMenu()
    qtbot.addWidget(help_menu)

    # WHEN
    help_menu.documentation_action.trigger()

    # THEN
    assert opened_urls == [QUrl("https://c4seus.github.io/lacis/guide/")]


def test_reporting_a_problem_opens_the_issue_forms(qtbot: QtBot, opened_urls: list[QUrl]) -> None:
    # GIVEN
    help_menu = HelpMenu()
    qtbot.addWidget(help_menu)
    report_problem = next(
        action for action in help_menu.actions() if action.text() == REPORT_PROBLEM_ACTION_TEXT
    )

    # WHEN
    report_problem.trigger()

    # THEN
    assert opened_urls == [QUrl("https://github.com/c4seus/lacis/issues/new/choose")]
