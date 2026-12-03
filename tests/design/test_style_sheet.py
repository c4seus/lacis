import re
from dataclasses import astuple, replace

import pytest
from PySide6.QtCore import QMessageLogContext, QtMsgType, qInstallMessageHandler
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from lacis.design.style_sheet import build_style_sheet, font_family_list
from lacis.design.tokens import LIGHT_THEME, Theme
from themes import THEMES

HEXADECIMAL_COLOUR = re.compile(r"#[0-9a-fA-F]{6}\b")


def styled_widget(qtbot: QtBot, widget: QWidget, theme: Theme) -> QWidget:
    qtbot.addWidget(widget)
    widget.setStyleSheet(build_style_sheet(theme))
    widget.ensurePolished()

    return widget


@pytest.mark.parametrize("theme", THEMES, ids=lambda theme: theme.name)
def test_every_colour_of_the_style_sheet_comes_from_the_tokens(theme: Theme) -> None:
    # GIVEN
    token_colours = set(astuple(theme.colours))

    # WHEN
    style_sheet_colours = set(HEXADECIMAL_COLOUR.findall(build_style_sheet(theme)))

    # THEN
    assert style_sheet_colours
    assert style_sheet_colours <= token_colours


def test_changing_a_token_changes_the_style_sheet() -> None:
    # GIVEN
    changed_theme = replace(LIGHT_THEME, colours=replace(LIGHT_THEME.colours, accent="#123456"))

    # WHEN
    changed_style_sheet = build_style_sheet(changed_theme)

    # THEN
    assert "#123456" in changed_style_sheet
    assert LIGHT_THEME.colours.accent not in changed_style_sheet


@pytest.mark.parametrize("theme", THEMES, ids=lambda theme: theme.name)
def test_text_takes_the_colour_of_the_theme(qtbot: QtBot, theme: Theme) -> None:
    # WHEN
    label = styled_widget(qtbot, QLabel("Lacis"), theme)

    # THEN
    assert label.palette().color(QPalette.ColorRole.WindowText) == QColor(theme.colours.text)


@pytest.mark.parametrize("theme", THEMES, ids=lambda theme: theme.name)
def test_muted_labels_take_the_muted_colour(qtbot: QtBot, theme: Theme) -> None:
    # GIVEN
    label = QLabel("4 signaux")
    label.setProperty("tone", "muted")

    # WHEN
    styled_label = styled_widget(qtbot, label, theme)

    # THEN
    assert styled_label.palette().color(QPalette.ColorRole.WindowText) == QColor(
        theme.colours.muted_text
    )


@pytest.mark.parametrize("theme", THEMES, ids=lambda theme: theme.name)
def test_primary_buttons_use_the_text_colour_on_accent(qtbot: QtBot, theme: Theme) -> None:
    # GIVEN
    button = QPushButton("Rechercher")
    button.setProperty("variant", "primary")

    # WHEN
    styled_button = styled_widget(qtbot, button, theme)

    # THEN
    assert styled_button.palette().color(QPalette.ColorRole.ButtonText) == QColor(
        theme.colours.text_on_accent
    )


def test_widgets_use_the_font_sizes_and_families_of_the_tokens(qtbot: QtBot) -> None:
    # WHEN
    field = styled_widget(qtbot, QLineEdit(), LIGHT_THEME)

    # THEN
    assert field.font().pixelSize() == LIGHT_THEME.font_sizes.body
    assert field.font().families()[0] == "Inter"


def test_font_families_are_quoted_and_listed_in_order() -> None:
    # WHEN
    families = font_family_list(("Inter", "Segoe UI"))

    # THEN
    assert families == '"Inter", "Segoe UI"'


@pytest.mark.parametrize("theme", THEMES, ids=lambda theme: theme.name)
def test_qt_parses_the_style_sheet_without_warning(qtbot: QtBot, theme: Theme) -> None:
    # GIVEN
    messages: list[str] = []

    def record_message(message_type: QtMsgType, context: QMessageLogContext, message: str) -> None:
        messages.append(message)

    previous_handler = qInstallMessageHandler(record_message)

    # WHEN
    try:
        button = styled_widget(qtbot, QPushButton("Rechercher"), theme)
        button.show()
        qtbot.waitExposed(button)
    finally:
        qInstallMessageHandler(previous_handler)

    # THEN
    assert not [message for message in messages if "style" in message.lower()]
