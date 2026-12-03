from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QByteArray, QPoint, QRect, QSettings, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QToolButton
from pytestqt.qtbot import QtBot

from lacis.design.application_icon import LARGE_MASTER, SMALL_MASTERS
from lacis.design.icons import (
    CURRENT_COLOUR,
    ICON_DIRECTORY,
    LOGO_NAME,
    IconFactory,
    ThemedSvgIconEngine,
    UnknownIconError,
    colour_icon_source,
    colour_logo_source,
    icon_colour,
    read_icon_source,
)
from lacis.design.theme_controller import ThemeController, ThemePreference
from lacis.design.tokens import DARK_THEME, LIGHT_THEME, Colours
from theme_cleanup import stop_following_the_system

ICON_NAMES = (
    "chevron-down",
    "close",
    "collapse",
    "contrast",
    "copy",
    "error",
    "expand",
    "external",
    "filter",
    "fit",
    "graph",
    "help",
    "information",
    "layout",
    "list",
    "monitor",
    "moon",
    "more",
    "plus",
    "refresh",
    "search",
    "success",
    "sun",
    "zoom-in",
    "zoom-out",
)
PREVIEW_SIZE = QSize(48, 48)


def most_opaque_colour(image: QImage) -> QColor:
    most_opaque = QColor(Qt.GlobalColor.transparent)

    for row in range(image.height()):
        for column in range(image.width()):
            colour = image.pixelColor(column, row)

            if colour.alpha() > most_opaque.alpha():
                most_opaque = colour

    return most_opaque


def colours_of(image: QImage) -> set[str]:
    return {
        image.pixelColor(column, row).name()
        for row in range(image.height())
        for column in range(image.width())
        if image.pixelColor(column, row).alpha() == 255
    }


@pytest.mark.parametrize("name", [*ICON_NAMES, LOGO_NAME])
def test_every_icon_is_a_valid_svg_file(name: str) -> None:
    # WHEN
    source = read_icon_source(name)

    # THEN
    assert QSvgRenderer(QByteArray(source.encode("utf-8"))).isValid()


@pytest.mark.parametrize("name", ICON_NAMES)
def test_every_icon_takes_its_colour_from_the_theme(name: str) -> None:
    # WHEN
    source = read_icon_source(name)

    # THEN
    assert CURRENT_COLOUR in source


def test_every_svg_file_of_the_icon_directory_is_listed() -> None:
    # GIVEN
    application_masters = {Path(name).stem for name in (LARGE_MASTER, *SMALL_MASTERS.values())}

    # WHEN
    files = {path.stem for path in ICON_DIRECTORY.glob("*.svg")}

    # THEN
    assert files == {*ICON_NAMES, LOGO_NAME, *application_masters}


def test_an_unknown_icon_is_refused() -> None:
    # WHEN
    with pytest.raises(UnknownIconError) as refusal:
        read_icon_source("unknown")

    # THEN
    assert refusal.value.args == ("unknown",)


@pytest.mark.parametrize(
    ("mode", "state", "token"),
    [
        (QIcon.Mode.Normal, QIcon.State.Off, "muted_text"),
        (QIcon.Mode.Active, QIcon.State.Off, "text"),
        (QIcon.Mode.Selected, QIcon.State.Off, "text"),
        (QIcon.Mode.Normal, QIcon.State.On, "accent"),
        (QIcon.Mode.Disabled, QIcon.State.On, "faint_text"),
        (QIcon.Mode.Disabled, QIcon.State.Off, "faint_text"),
    ],
)
def test_each_icon_mode_has_its_colour_token(
    mode: QIcon.Mode, state: QIcon.State, token: str
) -> None:
    # GIVEN
    colours = LIGHT_THEME.colours

    # WHEN
    colour = icon_colour(colours, mode, state)

    # THEN
    assert colour == getattr(colours, token)


def test_colouring_an_icon_replaces_every_current_colour() -> None:
    # GIVEN
    source = read_icon_source("more")

    # WHEN
    coloured = colour_icon_source(source, "#123456")

    # THEN
    assert CURRENT_COLOUR not in coloured
    assert coloured.count("#123456") == source.count(CURRENT_COLOUR)


def test_the_logo_keeps_its_colours_in_the_light_theme() -> None:
    # GIVEN
    source = read_icon_source(LOGO_NAME)

    # WHEN
    coloured = colour_logo_source(source, LIGHT_THEME.colours)

    # THEN
    assert coloured == source


def test_the_logo_takes_the_entity_colours_of_the_dark_theme() -> None:
    # WHEN
    dark_logo = colour_logo_source(read_icon_source(LOGO_NAME), DARK_THEME.colours)

    # THEN
    assert DARK_THEME.colours.muted_text in dark_logo
    assert DARK_THEME.colours.company in dark_logo
    assert DARK_THEME.colours.person in dark_logo
    assert DARK_THEME.colours.address in dark_logo
    assert LIGHT_THEME.colours.company not in dark_logo


def test_an_icon_is_painted_with_the_colours_provided(qapp: QApplication) -> None:
    # GIVEN
    icon = IconFactory(lambda: LIGHT_THEME.colours).icon("search")

    # WHEN
    pixmap = icon.pixmap(PREVIEW_SIZE)

    # THEN
    assert most_opaque_colour(pixmap.toImage()) == QColor(LIGHT_THEME.colours.muted_text)


def test_an_icon_follows_the_colours_when_they_change(qapp: QApplication) -> None:
    # GIVEN
    current_colours: list[Colours] = [LIGHT_THEME.colours]
    icon = IconFactory(lambda: current_colours[0]).icon("search")
    icon.pixmap(PREVIEW_SIZE)
    current_colours[0] = DARK_THEME.colours

    # WHEN
    pixmap = icon.pixmap(PREVIEW_SIZE)

    # THEN
    assert most_opaque_colour(pixmap.toImage()) == QColor(DARK_THEME.colours.muted_text)


def test_a_disabled_icon_uses_the_faint_colour(qapp: QApplication) -> None:
    # GIVEN
    icon = IconFactory(lambda: LIGHT_THEME.colours).icon("search")

    # WHEN
    pixmap = icon.pixmap(PREVIEW_SIZE, QIcon.Mode.Disabled)

    # THEN
    assert most_opaque_colour(pixmap.toImage()) == QColor(LIGHT_THEME.colours.faint_text)


@pytest.mark.parametrize(
    ("mode", "token"),
    [(QIcon.Mode.Normal, "text_on_accent"), (QIcon.Mode.Disabled, "faint_text")],
)
def test_an_icon_on_an_accent_background_takes_the_text_on_accent_colour(
    qapp: QApplication, mode: QIcon.Mode, token: str
) -> None:
    # GIVEN
    icon = IconFactory(lambda: DARK_THEME.colours).icon_on_accent("plus")

    # WHEN
    pixmap = icon.pixmap(PREVIEW_SIZE, mode)

    # THEN
    assert most_opaque_colour(pixmap.toImage()) == QColor(getattr(DARK_THEME.colours, token))


def test_icons_stay_sharp_on_high_density_screens(qapp: QApplication) -> None:
    # GIVEN
    icon = IconFactory(lambda: LIGHT_THEME.colours).icon("search")

    # WHEN
    pixmap = icon.pixmap(PREVIEW_SIZE, 2.0)

    # THEN
    assert pixmap.devicePixelRatio() == 2.0
    assert pixmap.size() == PREVIEW_SIZE * 2


def test_the_logo_is_painted_with_the_entity_colours(qapp: QApplication) -> None:
    # GIVEN
    logo = IconFactory(lambda: LIGHT_THEME.colours).logo()

    # WHEN
    painted_colours = colours_of(logo.pixmap(PREVIEW_SIZE).toImage())

    # THEN
    assert {
        LIGHT_THEME.colours.company,
        LIGHT_THEME.colours.person,
        LIGHT_THEME.colours.address,
    } <= painted_colours


@pytest.fixture
def search_button(qtbot: QtBot, theme_controller: ThemeController) -> QToolButton:
    factory = IconFactory(lambda: theme_controller.current_theme.colours)
    button = QToolButton()
    button.setIcon(factory.icon("search"))
    button.setIconSize(PREVIEW_SIZE)
    qtbot.addWidget(button)
    button.show()
    qtbot.waitExposed(button)

    return button


@pytest.fixture
def theme_controller(qapp: QApplication, settings: QSettings) -> Iterator[ThemeController]:
    controller = ThemeController(qapp, settings)
    yield controller
    stop_following_the_system(controller)
    qapp.styleHints().setColorScheme(Qt.ColorScheme.Unknown)
    qapp.setStyleSheet("")


def test_a_button_icon_takes_the_colour_of_the_light_theme(
    search_button: QToolButton, theme_controller: ThemeController
) -> None:
    # WHEN
    theme_controller.set_preference(ThemePreference.LIGHT)

    # THEN
    assert LIGHT_THEME.colours.muted_text in colours_of(search_button.grab().toImage())


def test_a_button_icon_changes_colour_when_the_theme_changes(
    search_button: QToolButton, theme_controller: ThemeController
) -> None:
    # GIVEN
    theme_controller.set_preference(ThemePreference.LIGHT)

    # WHEN
    theme_controller.set_preference(ThemePreference.DARK)

    # THEN
    dark_colours = colours_of(search_button.grab().toImage())
    assert DARK_THEME.colours.muted_text in dark_colours
    assert LIGHT_THEME.colours.muted_text not in dark_colours


def test_the_icon_engine_paints_directly_on_a_painter(qapp: QApplication) -> None:
    # GIVEN
    icon = IconFactory(lambda: LIGHT_THEME.colours).icon("search")
    image = QImage(PREVIEW_SIZE, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)

    # WHEN
    icon.paint(painter, QRect(QPoint(0, 0), PREVIEW_SIZE))
    painter.end()

    # THEN
    assert most_opaque_colour(image) == QColor(LIGHT_THEME.colours.muted_text)


def test_a_copy_of_the_icon_engine_gives_the_same_pixmaps(qapp: QApplication) -> None:
    # GIVEN
    engine = ThemedSvgIconEngine(
        lambda mode, state: colour_icon_source(read_icon_source("search"), "#123456")
    )

    # WHEN
    pixmap = engine.clone().pixmap(PREVIEW_SIZE, QIcon.Mode.Normal, QIcon.State.Off)

    # THEN
    assert pixmap.size() == PREVIEW_SIZE
    assert most_opaque_colour(pixmap.toImage()) == QColor("#123456")


def test_the_icon_engine_gives_pixmaps(qapp: QApplication) -> None:
    # GIVEN
    engine = ThemedSvgIconEngine(
        lambda mode, state: colour_icon_source(read_icon_source("search"), "#123456")
    )

    # WHEN
    pixmap = engine.pixmap(PREVIEW_SIZE, QIcon.Mode.Normal, QIcon.State.Off)

    # THEN
    assert pixmap.size() == PREVIEW_SIZE
    assert most_opaque_colour(pixmap.toImage()) == QColor("#123456")
