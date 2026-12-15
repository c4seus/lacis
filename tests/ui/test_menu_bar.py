from collections.abc import Callable

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QAction, QColor, QKeySequence, QUndoCommand
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu
from pytestqt.qtbot import QtBot

from lacis.design.theme_controller import ThemeController, ThemePreference
from lacis.design.tokens import DARK_THEME, LIGHT_THEME, Theme
from lacis.history import InvestigationHistory
from lacis.ui.help_menu import HelpMenu
from lacis.ui.main_window import GEOMETRY_SETTING_KEY
from lacis.ui.menu_bar import MainMenuBar
from lacis.ui.theme_menu import ThemeMenu
from main_windows import open_main_window

MNEMONIC_MARKER = "&"


def mnemonic(text: str) -> str:
    marker_position = text.index(MNEMONIC_MARKER)

    return text[marker_position + 1].lower()


def all_menus(menus: list[QMenu]) -> list[QMenu]:
    found_menus: list[QMenu] = []

    for menu in menus:
        found_menus.append(menu)
        submenus = [action.menu() for action in menu.actions()]
        found_menus.extend(
            all_menus([submenu for submenu in submenus if isinstance(submenu, QMenu)])
        )

    return found_menus


def create_menu_bar(qtbot: QtBot, theme_controller: ThemeController) -> MainMenuBar:
    menu_bar = MainMenuBar(ThemeMenu(theme_controller), HelpMenu())
    qtbot.addWidget(menu_bar)

    return menu_bar


def test_the_menu_bar_has_the_five_usual_menus(
    qtbot: QtBot, theme_controller: ThemeController
) -> None:
    # WHEN
    menu_bar = create_menu_bar(qtbot, theme_controller)

    # THEN
    assert [menu.title() for menu in menu_bar.menus()] == [
        "&Fichier",
        "&Édition",
        "&Affichage",
        "&Enquête",
        "Ai&de",
    ]


def test_every_menu_has_its_own_mnemonic(qtbot: QtBot, theme_controller: ThemeController) -> None:
    # WHEN
    menu_bar = create_menu_bar(qtbot, theme_controller)

    # THEN
    mnemonics = [mnemonic(menu.title()) for menu in menu_bar.menus()]
    assert len(set(mnemonics)) == len(mnemonics)


def test_quit_is_in_the_file_menu_with_ctrl_q(
    qtbot: QtBot, theme_controller: ThemeController
) -> None:
    # WHEN
    menu_bar = create_menu_bar(qtbot, theme_controller)

    # THEN
    assert menu_bar.file_menu.actions()[-1] is menu_bar.quit_action
    assert menu_bar.quit_action.text() == "&Quitter"
    assert menu_bar.quit_action.shortcut() == QKeySequence("Ctrl+Q")


def test_a_new_investigation_starts_from_the_file_menu_with_ctrl_n(
    qtbot: QtBot, theme_controller: ThemeController
) -> None:
    # WHEN
    menu_bar = create_menu_bar(qtbot, theme_controller)

    # THEN
    actions = menu_bar.file_menu.actions()
    first_action, close_action, _preview, _export, separator, quit_action = actions
    assert first_action is menu_bar.new_investigation_action
    assert close_action is menu_bar.close_investigation_action
    assert close_action.text() == "&Fermer l'enquête"
    assert close_action.shortcut() == QKeySequence("Ctrl+W")
    assert not close_action.isEnabled()
    assert separator.isSeparator()
    assert quit_action is menu_bar.quit_action
    assert menu_bar.new_investigation_action.text() == "&Nouvelle enquête…"
    assert menu_bar.new_investigation_action.shortcut() == QKeySequence("Ctrl+N")


def test_menus_with_entries_are_enabled(qtbot: QtBot, theme_controller: ThemeController) -> None:
    # WHEN
    menu_bar = create_menu_bar(qtbot, theme_controller)

    # THEN
    assert menu_bar.file_menu.menuAction().isEnabled()
    assert menu_bar.investigation_menu.menuAction().isEnabled()


def test_menus_without_entries_are_disabled(
    qtbot: QtBot, theme_controller: ThemeController
) -> None:
    # GIVEN
    menu_bar = create_menu_bar(qtbot, theme_controller)
    menu_bar.investigation_menu.clear()

    # WHEN
    menu_bar.update_menu_availability()

    # THEN
    assert not menu_bar.investigation_menu.menuAction().isEnabled()


def test_the_main_window_shows_the_menu_bar(
    qtbot: QtBot, settings: QSettings, theme_controller: ThemeController
) -> None:
    # WHEN
    main_window = open_main_window(qtbot, settings, theme_controller)

    # THEN
    assert main_window.menuBar() is main_window.main_menu_bar
    assert main_window.main_menu_bar.isVisible()


def test_alt_opens_the_menu_bar_on_the_file_menu(
    qtbot: QtBot, settings: QSettings, theme_controller: ThemeController
) -> None:
    # GIVEN
    main_window = open_main_window(qtbot, settings, theme_controller)

    # WHEN
    QTest.keyClick(main_window, Qt.Key.Key_Alt)

    # THEN
    assert QApplication.focusWidget() is main_window.main_menu_bar
    assert (
        main_window.main_menu_bar.activeAction()
        is main_window.main_menu_bar.file_menu.menuAction()
    )


def test_quit_closes_the_window_and_saves_its_geometry(
    qtbot: QtBot, settings: QSettings, theme_controller: ThemeController
) -> None:
    # GIVEN
    main_window = open_main_window(qtbot, settings, theme_controller)

    # WHEN
    main_window.main_menu_bar.quit_action.trigger()

    # THEN
    assert not main_window.isVisible()
    assert settings.contains(GEOMETRY_SETTING_KEY)


@pytest.mark.parametrize(
    ("preference", "theme"),
    [(ThemePreference.LIGHT, LIGHT_THEME), (ThemePreference.DARK, DARK_THEME)],
    ids=["light", "dark"],
)
def test_the_menu_bar_follows_the_theme(
    qtbot: QtBot,
    settings: QSettings,
    theme_controller: ThemeController,
    preference: ThemePreference,
    theme: Theme,
) -> None:
    # GIVEN
    main_window = open_main_window(qtbot, settings, theme_controller)

    # WHEN
    theme_controller.set_preference(preference)

    # THEN
    menu_bar = main_window.main_menu_bar
    menu_bar_image = menu_bar.grab().toImage()
    assert menu_bar_image.pixelColor(menu_bar.width() - 4, 2) == QColor(theme.colours.surface)


def test_the_view_menu_offers_the_theme_choice(
    qtbot: QtBot, theme_controller: ThemeController
) -> None:
    # GIVEN
    theme_menu = ThemeMenu(theme_controller)

    # WHEN
    menu_bar = MainMenuBar(theme_menu, HelpMenu())
    qtbot.addWidget(menu_bar)

    # THEN
    actions = [action for action in menu_bar.view_menu.actions() if not action.isSeparator()]
    assert actions == [
        menu_bar.queue_action,
        menu_bar.list_action,
        menu_bar.zoom_in_action,
        menu_bar.zoom_out_action,
        menu_bar.fit_action,
        menu_bar.layout_action,
        menu_bar.details_menu.menuAction(),
        theme_menu.menuAction(),
        menu_bar.text_size_menu.menuAction(),
        menu_bar.reduced_motion_action,
    ]
    assert [action.shortcut().toString() for action in menu_bar.graph_actions] == [
        "Ctrl++",
        "Ctrl+-",
        "Ctrl+0",
        "Ctrl+Shift+R",
    ]
    assert menu_bar.zoom_in_action.shortcuts()[1].toString() == "Ctrl+="
    assert not any(action.isEnabled() for action in menu_bar.graph_actions)
    assert menu_bar.queue_action.isCheckable()
    assert not menu_bar.queue_action.isEnabled()
    assert menu_bar.view_menu.menuAction().isEnabled()


def test_the_view_menu_and_the_theme_button_share_the_same_menu(
    qtbot: QtBot, settings: QSettings, theme_controller: ThemeController
) -> None:
    # WHEN
    main_window = open_main_window(qtbot, settings, theme_controller)

    # THEN
    shared_menu = main_window.header_bar.theme_menu
    assert main_window.header_bar.theme_button.menu() is shared_menu
    assert main_window.main_menu_bar.view_menu.actions()[-3] is shared_menu.menuAction()


def test_the_view_menu_and_the_theme_button_share_the_same_choice(
    qtbot: QtBot, settings: QSettings, theme_controller: ThemeController
) -> None:
    # GIVEN
    main_window = open_main_window(qtbot, settings, theme_controller)

    # WHEN
    main_window.header_bar.theme_menu.preference_actions[ThemePreference.DARK].trigger()

    # THEN
    assert theme_controller.current_theme is DARK_THEME


def test_every_entry_of_a_menu_has_its_own_mnemonic(
    qtbot: QtBot, theme_controller: ThemeController
) -> None:
    # WHEN
    menu_bar = create_menu_bar(qtbot, theme_controller)

    # THEN
    checked_menus = 0

    for menu in all_menus(menu_bar.menus()):
        entries = [action.text() for action in menu.actions() if not action.isSeparator()]
        mnemonics = [mnemonic(entry) for entry in entries]
        assert len(set(mnemonics)) == len(mnemonics), menu.title()
        checked_menus += 1
    assert checked_menus == len(menu_bar.menus()) + 4


def test_the_help_menu_and_the_help_button_share_the_same_entries(
    qtbot: QtBot, settings: QSettings, theme_controller: ThemeController
) -> None:
    # WHEN
    main_window = open_main_window(qtbot, settings, theme_controller)

    # THEN
    shared_menu = main_window.header_bar.help_menu
    assert main_window.header_bar.help_button.menu() is shared_menu
    assert main_window.main_menu_bar.help_menu is shared_menu
    assert main_window.main_menu_bar.actions()[-1] is shared_menu.menuAction()


class NoteCommand(QUndoCommand):
    def __init__(self, notes: list[str]) -> None:
        super().__init__("la décision d'homonyme")
        self.notes = notes

    def redo(self) -> None:
        self.notes.append("même personne")

    def undo(self) -> None:
        self.notes.pop()


def visible_text(action: QAction) -> str:
    return action.text().replace("&", "")


def test_the_edit_menu_offers_undo_and_redo_with_their_shortcuts(
    qtbot: QtBot, theme_controller: ThemeController
) -> None:
    # WHEN
    menu_bar = create_menu_bar(qtbot, theme_controller)

    # THEN
    actions = [action for action in menu_bar.edit_menu.actions() if not action.isSeparator()]
    assert actions == [menu_bar.undo_action, menu_bar.redo_action, menu_bar.sources_action]
    assert menu_bar.edit_menu.menuAction().isEnabled()
    assert menu_bar.undo_action.shortcut() == QKeySequence("Ctrl+Z")
    assert menu_bar.redo_action.shortcut() == QKeySequence("Ctrl+Shift+Z")
    assert mnemonic(menu_bar.undo_action.text()) != mnemonic(menu_bar.redo_action.text())


def test_undo_and_redo_are_disabled_when_there_is_nothing_to_undo(
    qtbot: QtBot, theme_controller: ThemeController
) -> None:
    # WHEN
    menu_bar = create_menu_bar(qtbot, theme_controller)

    # THEN
    assert visible_text(menu_bar.undo_action) == "Annuler"
    assert not menu_bar.undo_action.isEnabled()
    assert not menu_bar.redo_action.isEnabled()


def test_an_empty_history_leaves_undo_disabled(
    qtbot: QtBot, theme_controller: ThemeController
) -> None:
    # GIVEN
    menu_bar = create_menu_bar(qtbot, theme_controller)

    # WHEN
    menu_bar.show_history(InvestigationHistory(menu_bar))

    # THEN
    assert not menu_bar.undo_action.isEnabled()


def menu_bar_with_a_decision(
    qtbot: QtBot, theme_controller: ThemeController, notes: list[str]
) -> MainMenuBar:
    menu_bar = create_menu_bar(qtbot, theme_controller)
    history = InvestigationHistory(menu_bar)
    menu_bar.show_history(history)
    history.record(NoteCommand(notes))

    return menu_bar


def test_the_undo_entries_name_the_action_they_apply_to(
    qtbot: QtBot, theme_controller: ThemeController
) -> None:
    # GIVEN
    menu_bar = create_menu_bar(qtbot, theme_controller)
    history = InvestigationHistory(menu_bar)
    menu_bar.show_history(history)

    # WHEN
    history.record(NoteCommand([]))

    # THEN
    assert visible_text(menu_bar.undo_action) == "Annuler la décision d'homonyme"
    assert menu_bar.undo_action.isEnabled()


def test_undo_takes_back_the_last_action(qtbot: QtBot, theme_controller: ThemeController) -> None:
    # GIVEN
    notes: list[str] = []
    menu_bar = menu_bar_with_a_decision(qtbot, theme_controller, notes)

    # WHEN
    menu_bar.undo_action.trigger()

    # THEN
    assert notes == []
    assert visible_text(menu_bar.redo_action) == "Rétablir la décision d'homonyme"
    assert not menu_bar.undo_action.isEnabled()


def test_redo_applies_the_undone_action_again(
    qtbot: QtBot, theme_controller: ThemeController
) -> None:
    # GIVEN
    notes: list[str] = []
    menu_bar = menu_bar_with_a_decision(qtbot, theme_controller, notes)
    menu_bar.undo_action.trigger()

    # WHEN
    menu_bar.redo_action.trigger()

    # THEN
    assert notes == ["même personne"]


def test_the_entries_follow_the_history_of_the_investigation_shown(
    qtbot: QtBot, theme_controller: ThemeController
) -> None:
    # GIVEN
    menu_bar = menu_bar_with_a_decision(qtbot, theme_controller, [])

    # WHEN
    menu_bar.show_history(InvestigationHistory(menu_bar))

    # THEN
    assert not menu_bar.undo_action.isEnabled()


def test_the_entries_come_back_with_the_history_shown_again(
    qtbot: QtBot, theme_controller: ThemeController
) -> None:
    # GIVEN
    menu_bar = create_menu_bar(qtbot, theme_controller)
    first_history = InvestigationHistory(menu_bar)
    first_history.record(NoteCommand([]))
    menu_bar.show_history(first_history)
    menu_bar.show_history(InvestigationHistory(menu_bar))

    # WHEN
    menu_bar.show_history(first_history)

    # THEN
    assert menu_bar.undo_action.isEnabled()
    assert len(menu_bar.histories.stacks()) == 3


def test_the_entries_are_disabled_without_a_history(
    qtbot: QtBot, theme_controller: ThemeController
) -> None:
    # GIVEN
    menu_bar = menu_bar_with_a_decision(qtbot, theme_controller, [])

    # WHEN
    menu_bar.show_history(None)

    # THEN
    assert not menu_bar.undo_action.isEnabled()


def test_the_details_tabs_are_reached_from_the_view_menu(
    qtbot: QtBot, theme_controller: ThemeController
) -> None:
    # WHEN
    menu_bar = create_menu_bar(qtbot, theme_controller)

    # THEN
    actions = [action for action in menu_bar.details_menu.actions() if not action.isSeparator()]
    assert actions == [
        menu_bar.next_tab_action,
        menu_bar.previous_tab_action,
        *menu_bar.tab_actions,
    ]
    assert [action.shortcut().toString() for action in actions] == [
        "Ctrl+PgDown",
        "Ctrl+PgUp",
        "Alt+1",
        "Alt+2",
        "Alt+3",
        "Alt+4",
    ]
    assert [visible_text(action) for action in menu_bar.tab_actions] == [
        "Fiche",
        "Signaux",
        "Entités",
        "Journal",
    ]
    assert not any(action.isEnabled() for action in actions)


def test_the_investigation_menu_searches_and_expands_the_selection(
    qtbot: QtBot, theme_controller: ThemeController
) -> None:
    # WHEN
    menu_bar = create_menu_bar(qtbot, theme_controller)

    # THEN
    assert menu_bar.investigation_menu.actions() == [
        menu_bar.search_action,
        menu_bar.expand_action,
    ]
    assert [sequence.toString() for sequence in menu_bar.search_action.shortcuts()] == [
        "Ctrl+F",
        "/",
    ]
    assert menu_bar.expand_action.shortcut().toString() == "Ctrl+E"


@pytest.mark.parametrize(
    "action_of",
    [
        lambda menu_bar: menu_bar.search_action,
        lambda menu_bar: menu_bar.export_menu.menuAction(),
        lambda menu_bar: menu_bar.export_actions["json"],
        lambda menu_bar: menu_bar.preview_report_action,
    ],
    ids=["search", "export", "json", "preview"],
)
def test_the_investigation_entries_are_enabled_once_an_investigation_is_open(
    qtbot: QtBot, theme_controller: ThemeController, action_of: Callable[[MainMenuBar], QAction]
) -> None:
    # GIVEN
    menu_bar = create_menu_bar(qtbot, theme_controller)

    # WHEN
    menu_bar.show_investigation_actions(True)

    # THEN
    assert action_of(menu_bar).isEnabled()


def test_expanding_waits_for_a_selection_once_an_investigation_is_open(
    qtbot: QtBot, theme_controller: ThemeController
) -> None:
    # GIVEN
    menu_bar = create_menu_bar(qtbot, theme_controller)

    # WHEN
    menu_bar.show_investigation_actions(True)

    # THEN
    assert not menu_bar.expand_action.isEnabled()


@pytest.mark.parametrize(
    "action_of",
    [lambda menu_bar: menu_bar.search_action, lambda menu_bar: menu_bar.expand_action],
    ids=["search", "expand"],
)
def test_closing_the_investigation_disables_its_entries(
    qtbot: QtBot, theme_controller: ThemeController, action_of: Callable[[MainMenuBar], QAction]
) -> None:
    # GIVEN
    menu_bar = create_menu_bar(qtbot, theme_controller)
    menu_bar.show_investigation_actions(True)
    menu_bar.expand_action.setEnabled(True)

    # WHEN
    menu_bar.show_investigation_actions(False)

    # THEN
    assert not action_of(menu_bar).isEnabled()


def test_the_file_menu_exports_to_every_format(
    qtbot: QtBot, theme_controller: ThemeController
) -> None:
    # WHEN
    menu_bar = create_menu_bar(qtbot, theme_controller)

    # THEN
    export_action = menu_bar.file_menu.actions()[3]
    assert export_action.menu() is menu_bar.export_menu
    assert menu_bar.export_menu.title() == "E&xporter"
    assert [action.text() for action in menu_bar.export_menu.actions()] == [
        "&Rapport Markdown…",
        "Rapport &PDF…",
        "&JSON…",
        "&Obsidian…",
        "&Gephi…",
        "&Maltego…",
        "Format &HTML…",
    ]
    assert list(menu_bar.export_actions) == [
        "markdown_report",
        "pdf_report",
        "json",
        "obsidian",
        "gexf",
        "maltego",
        "html_graph",
    ]
    assert not export_action.isEnabled()
    assert not menu_bar.export_actions["json"].isEnabled()


def test_the_file_menu_offers_a_preview_of_the_report(
    qtbot: QtBot, theme_controller: ThemeController
) -> None:
    # WHEN
    menu_bar = create_menu_bar(qtbot, theme_controller)

    # THEN
    preview_action = menu_bar.file_menu.actions()[2]
    assert preview_action is menu_bar.preview_report_action
    assert preview_action.text() == "&Aperçu du rapport…"
    assert not preview_action.isEnabled()


def test_the_edit_menu_opens_the_sources_at_any_time(
    qtbot: QtBot, theme_controller: ThemeController
) -> None:
    # WHEN
    menu_bar = create_menu_bar(qtbot, theme_controller)

    # THEN
    assert menu_bar.sources_action.text() == "&Sources…"
    assert menu_bar.sources_action.isEnabled()
    texts = [action.text() for action in menu_bar.edit_menu.actions() if action.text()]
    assert len({mnemonic(text) for text in texts}) == len(texts)
