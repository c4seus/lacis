from collections.abc import Callable, Iterator
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from lacis.design import theme_controller as theme_controller_module
from lacis.design.style_sheet import build_style_sheet
from lacis.design.theme_controller import (
    DEFAULT_TEXT_SIZE,
    TEXT_SIZE_SETTING_KEY,
    TEXT_SIZES,
    THEME_PREFERENCE_SETTING_KEY,
    SystemContrast,
    ThemeController,
    ThemePreference,
    is_high_contrast,
    read_text_size,
    read_theme_preference,
    theme_for_colour_scheme,
)
from lacis.design.tokens import (
    DARK_THEME,
    HIGH_CONTRAST_DARK_THEME,
    HIGH_CONTRAST_LIGHT_THEME,
    LIGHT_THEME,
    Theme,
)
from theme_cleanup import stop_following_the_system

ControllerFactory = Callable[[], ThemeController]


@pytest.fixture
def create_theme_controller(
    qapp: QApplication, settings: QSettings
) -> Iterator[ControllerFactory]:
    created_controllers: list[ThemeController] = []
    font = qapp.font()

    def create() -> ThemeController:
        controller = ThemeController(qapp, settings)
        created_controllers.append(controller)

        return controller

    yield create

    for controller in created_controllers:
        stop_following_the_system(controller)
    qapp.styleHints().setColorScheme(Qt.ColorScheme.Unknown)
    qapp.setStyleSheet("")
    qapp.setFont(font)


def system_turns(qapp: QApplication, colour_scheme: Qt.ColorScheme) -> None:
    qapp.styleHints().colorSchemeChanged.emit(colour_scheme)


@pytest.mark.parametrize(
    ("colour_scheme", "expected_theme"),
    [
        (Qt.ColorScheme.Light, LIGHT_THEME),
        (Qt.ColorScheme.Dark, DARK_THEME),
        (Qt.ColorScheme.Unknown, LIGHT_THEME),
    ],
    ids=["light", "dark", "unknown"],
)
def test_each_system_colour_scheme_has_its_theme(
    colour_scheme: Qt.ColorScheme, expected_theme: Theme
) -> None:
    # WHEN
    theme = theme_for_colour_scheme(colour_scheme)

    # THEN
    assert theme is expected_theme


def test_without_a_choice_the_theme_of_the_system_is_used(
    qapp: QApplication, create_theme_controller: ControllerFactory
) -> None:
    # WHEN
    theme_controller = create_theme_controller()

    # THEN
    expected_theme = theme_for_colour_scheme(qapp.styleHints().colorScheme())
    assert theme_controller.preference == ThemePreference.SYSTEM
    assert theme_controller.current_theme is expected_theme
    assert qapp.styleSheet() == build_style_sheet(expected_theme)


def test_without_a_choice_the_theme_follows_the_system_while_running(
    qapp: QApplication, qtbot: QtBot, create_theme_controller: ControllerFactory
) -> None:
    # GIVEN
    theme_controller = create_theme_controller()
    system_turns(qapp, Qt.ColorScheme.Light)

    # WHEN
    with qtbot.waitSignal(theme_controller.theme_changed) as changed:
        system_turns(qapp, Qt.ColorScheme.Dark)

    # THEN
    assert changed.args == [DARK_THEME]
    assert qapp.styleSheet() == build_style_sheet(DARK_THEME)


def test_without_a_choice_the_theme_comes_back_to_light_with_the_system(
    qapp: QApplication, qtbot: QtBot, create_theme_controller: ControllerFactory
) -> None:
    # GIVEN
    theme_controller = create_theme_controller()
    system_turns(qapp, Qt.ColorScheme.Dark)

    # WHEN
    with qtbot.waitSignal(theme_controller.theme_changed) as changed:
        system_turns(qapp, Qt.ColorScheme.Light)

    # THEN
    assert changed.args == [LIGHT_THEME]
    assert qapp.styleSheet() == build_style_sheet(LIGHT_THEME)


@pytest.mark.parametrize(
    ("preference", "forced_theme", "other_system_scheme"),
    [
        (ThemePreference.LIGHT, LIGHT_THEME, Qt.ColorScheme.Dark),
        (ThemePreference.DARK, DARK_THEME, Qt.ColorScheme.Light),
    ],
    ids=["light", "dark"],
)
def test_a_forced_theme_ignores_the_system(
    qapp: QApplication,
    create_theme_controller: ControllerFactory,
    preference: ThemePreference,
    forced_theme: Theme,
    other_system_scheme: Qt.ColorScheme,
) -> None:
    # GIVEN
    theme_controller = create_theme_controller()
    theme_controller.set_preference(preference)

    # WHEN
    system_turns(qapp, other_system_scheme)

    # THEN
    assert theme_controller.current_theme is forced_theme
    assert qapp.styleSheet() == build_style_sheet(forced_theme)


@pytest.mark.parametrize("preference", list(ThemePreference), ids=str)
def test_the_choice_stays_in_place_after_a_restart(
    qapp: QApplication,
    create_theme_controller: ControllerFactory,
    preference: ThemePreference,
) -> None:
    # GIVEN
    create_theme_controller().set_preference(preference)

    # WHEN
    restarted_controller = create_theme_controller()

    # THEN
    assert restarted_controller.preference == preference


def test_a_forced_dark_theme_is_applied_again_after_a_restart(
    qapp: QApplication, create_theme_controller: ControllerFactory
) -> None:
    # GIVEN
    create_theme_controller().set_preference(ThemePreference.DARK)
    qapp.setStyleSheet("")

    # WHEN
    restarted_controller = create_theme_controller()

    # THEN
    assert restarted_controller.current_theme is DARK_THEME
    assert qapp.styleSheet() == build_style_sheet(DARK_THEME)


def test_going_back_to_the_system_choice_follows_the_system_again(
    qapp: QApplication, create_theme_controller: ControllerFactory
) -> None:
    # GIVEN
    theme_controller = create_theme_controller()
    theme_controller.set_preference(ThemePreference.LIGHT)
    theme_controller.set_preference(ThemePreference.SYSTEM)

    # WHEN
    system_turns(qapp, Qt.ColorScheme.Dark)

    # THEN
    assert theme_controller.current_theme is DARK_THEME


def test_changing_the_choice_announces_it(
    qtbot: QtBot, create_theme_controller: ControllerFactory
) -> None:
    # GIVEN
    theme_controller = create_theme_controller()

    # WHEN
    with qtbot.waitSignal(theme_controller.preference_changed) as preference_signal:
        theme_controller.set_preference(ThemePreference.DARK)

    # THEN
    assert preference_signal.args == [ThemePreference.DARK]


@pytest.mark.parametrize("stored_value", [None, "", "blue", 3], ids=repr)
def test_an_unknown_stored_choice_falls_back_to_the_system(
    settings: QSettings, stored_value: object
) -> None:
    # GIVEN
    if stored_value is not None:
        settings.setValue(THEME_PREFERENCE_SETTING_KEY, stored_value)

    # WHEN
    preference = read_theme_preference(settings)

    # THEN
    assert preference == ThemePreference.SYSTEM


@pytest.mark.parametrize(
    ("preference", "theme"),
    [(ThemePreference.LIGHT, LIGHT_THEME), (ThemePreference.DARK, DARK_THEME)],
    ids=["light", "dark"],
)
def test_links_take_the_accent_colour_of_the_theme(
    qapp: QApplication,
    create_theme_controller: ControllerFactory,
    preference: ThemePreference,
    theme: Theme,
) -> None:
    # WHEN
    create_theme_controller().set_preference(preference)

    # THEN
    for role in (QPalette.ColorRole.Link, QPalette.ColorRole.LinkVisited):
        assert qapp.palette().color(role) == QColor(theme.colours.accent)


def test_the_text_size_is_designed_size_by_default(
    qapp: QApplication, create_theme_controller: ControllerFactory
) -> None:
    # WHEN
    theme_controller = create_theme_controller()

    # THEN
    assert theme_controller.text_size == DEFAULT_TEXT_SIZE == 100
    assert theme_controller.text_scale == 1.0
    assert qapp.font().pixelSize() == LIGHT_THEME.font_sizes.body


def test_a_larger_text_size_enlarges_every_text_of_the_theme(
    qtbot: QtBot, qapp: QApplication, create_theme_controller: ControllerFactory
) -> None:
    # GIVEN
    theme_controller = create_theme_controller()
    theme_controller.set_preference(ThemePreference.DARK)

    # WHEN
    with qtbot.waitSignal(theme_controller.text_size_changed) as changed:
        theme_controller.set_text_size(200)

    # THEN
    larger = DARK_THEME.with_text_scale(2)
    assert changed.args == [200]
    assert theme_controller.current_theme == larger
    assert theme_controller.base_theme is DARK_THEME
    assert qapp.font().pixelSize() == 28
    assert qapp.styleSheet() == build_style_sheet(larger)


def test_the_text_size_stays_when_the_theme_changes(
    create_theme_controller: ControllerFactory,
) -> None:
    # GIVEN
    theme_controller = create_theme_controller()
    theme_controller.set_preference(ThemePreference.DARK)
    theme_controller.set_text_size(200)

    # WHEN
    theme_controller.set_preference(ThemePreference.LIGHT)

    # THEN
    assert theme_controller.current_theme == LIGHT_THEME.with_text_scale(2)


def test_the_text_size_is_stored(
    settings: QSettings, create_theme_controller: ControllerFactory
) -> None:
    # GIVEN
    theme_controller = create_theme_controller()

    # WHEN
    theme_controller.set_text_size(150)

    # THEN
    assert settings.value(TEXT_SIZE_SETTING_KEY) == 150


def test_the_text_size_stays_in_place_after_a_restart(
    create_theme_controller: ControllerFactory,
) -> None:
    # GIVEN
    create_theme_controller().set_text_size(150)

    # WHEN
    restarted_controller = create_theme_controller()

    # THEN
    assert restarted_controller.text_size == 150
    assert restarted_controller.current_theme.font_sizes.body == 21


@pytest.mark.parametrize("stored_value", ["énorme", "120", 300, None], ids=str)
def test_an_unknown_stored_text_size_falls_back_to_the_designed_size(
    settings: QSettings, stored_value: object
) -> None:
    # GIVEN
    if stored_value is not None:
        settings.setValue(TEXT_SIZE_SETTING_KEY, stored_value)

    # WHEN
    text_size = read_text_size(settings)

    # THEN
    assert text_size == DEFAULT_TEXT_SIZE


def test_an_unknown_text_size_is_not_applied(create_theme_controller: ControllerFactory) -> None:
    # GIVEN
    theme_controller = create_theme_controller()

    # WHEN
    theme_controller.set_text_size(130)

    # THEN
    assert theme_controller.text_size == DEFAULT_TEXT_SIZE
    assert TEXT_SIZES == (100, 125, 150, 175, 200)


def test_the_font_size_of_the_system_enlarges_the_text(
    monkeypatch: pytest.MonkeyPatch, create_theme_controller: ControllerFactory
) -> None:
    # GIVEN
    monkeypatch.setattr(theme_controller_module, "system_text_scale", lambda: 1.2)

    # WHEN
    theme_controller = create_theme_controller()

    # THEN
    assert theme_controller.current_theme.font_sizes.body == 17


def test_the_text_size_adds_to_the_font_size_of_the_system(
    monkeypatch: pytest.MonkeyPatch, create_theme_controller: ControllerFactory
) -> None:
    # GIVEN
    monkeypatch.setattr(theme_controller_module, "system_text_scale", lambda: 1.2)
    theme_controller = create_theme_controller()

    # WHEN
    theme_controller.set_text_size(200)

    # THEN
    assert theme_controller.text_scale == pytest.approx(2.4)
    assert theme_controller.current_theme.font_sizes.body == 34


HIGH_CONTRAST = SimpleNamespace(name="HighContrast")
NO_PREFERENCE = SimpleNamespace(name="NoPreference")
QT_FOLLOWS_THE_SYSTEM_CONTRAST = hasattr(Qt, "ContrastPreference")


def system_contrast_turns(theme_controller: ThemeController, contrast: object) -> None:
    theme_controller.system_contrast.follow(contrast)


@pytest.mark.parametrize(
    ("colour_scheme", "expected_theme"),
    [
        (Qt.ColorScheme.Light, HIGH_CONTRAST_LIGHT_THEME),
        (Qt.ColorScheme.Dark, HIGH_CONTRAST_DARK_THEME),
        (Qt.ColorScheme.Unknown, HIGH_CONTRAST_LIGHT_THEME),
    ],
    ids=["light", "dark", "unknown"],
)
def test_each_system_colour_scheme_has_its_high_contrast_theme(
    colour_scheme: Qt.ColorScheme, expected_theme: Theme
) -> None:
    # WHEN
    theme = theme_for_colour_scheme(colour_scheme, high_contrast=True)

    # THEN
    assert theme is expected_theme


def test_without_a_choice_high_contrast_follows_the_system(
    qapp: QApplication, qtbot: QtBot, create_theme_controller: ControllerFactory
) -> None:
    # GIVEN
    theme_controller = create_theme_controller()
    system_turns(qapp, Qt.ColorScheme.Dark)

    # WHEN
    with qtbot.waitSignal(theme_controller.theme_changed) as high_contrast_signal:
        system_contrast_turns(theme_controller, HIGH_CONTRAST)

    # THEN
    assert high_contrast_signal.args == [HIGH_CONTRAST_DARK_THEME]
    assert theme_controller.high_contrast


def test_high_contrast_from_the_system_follows_its_light_or_dark_scheme(
    qapp: QApplication, create_theme_controller: ControllerFactory
) -> None:
    # GIVEN
    theme_controller = create_theme_controller()
    system_turns(qapp, Qt.ColorScheme.Dark)
    system_contrast_turns(theme_controller, HIGH_CONTRAST)

    # WHEN
    system_turns(qapp, Qt.ColorScheme.Light)

    # THEN
    assert theme_controller.current_theme is HIGH_CONTRAST_LIGHT_THEME
    assert qapp.styleSheet() == build_style_sheet(HIGH_CONTRAST_LIGHT_THEME)


def test_without_a_choice_high_contrast_ends_with_the_system(
    qapp: QApplication, create_theme_controller: ControllerFactory
) -> None:
    # GIVEN
    theme_controller = create_theme_controller()
    system_turns(qapp, Qt.ColorScheme.Light)
    system_contrast_turns(theme_controller, HIGH_CONTRAST)

    # WHEN
    system_contrast_turns(theme_controller, NO_PREFERENCE)

    # THEN
    assert theme_controller.current_theme is LIGHT_THEME
    assert not theme_controller.high_contrast


def test_a_forced_light_or_dark_theme_ignores_the_high_contrast_of_the_system(
    qapp: QApplication, create_theme_controller: ControllerFactory
) -> None:
    # GIVEN
    theme_controller = create_theme_controller()
    theme_controller.set_preference(ThemePreference.DARK)

    # WHEN
    system_contrast_turns(theme_controller, HIGH_CONTRAST)

    # THEN
    assert theme_controller.current_theme is DARK_THEME
    assert not theme_controller.high_contrast


def test_choosing_high_contrast_brings_it(create_theme_controller: ControllerFactory) -> None:
    # GIVEN
    theme_controller = create_theme_controller()

    # WHEN
    theme_controller.set_preference(ThemePreference.HIGH_CONTRAST)

    # THEN
    assert theme_controller.high_contrast


@pytest.mark.parametrize(
    ("scheme", "theme"),
    [
        (Qt.ColorScheme.Dark, HIGH_CONTRAST_DARK_THEME),
        (Qt.ColorScheme.Light, HIGH_CONTRAST_LIGHT_THEME),
    ],
    ids=["dark", "light"],
)
def test_the_high_contrast_choice_follows_the_light_or_dark_scheme_of_the_system(
    qapp: QApplication,
    create_theme_controller: ControllerFactory,
    scheme: Qt.ColorScheme,
    theme: Theme,
) -> None:
    # GIVEN
    theme_controller = create_theme_controller()
    theme_controller.set_preference(ThemePreference.HIGH_CONTRAST)

    # WHEN
    system_turns(qapp, scheme)

    # THEN
    assert theme_controller.current_theme is theme


def test_the_high_contrast_choice_ignores_the_contrast_of_the_system(
    qapp: QApplication, create_theme_controller: ControllerFactory
) -> None:
    # GIVEN
    theme_controller = create_theme_controller()
    theme_controller.set_preference(ThemePreference.HIGH_CONTRAST)
    system_turns(qapp, Qt.ColorScheme.Light)

    # WHEN
    system_contrast_turns(theme_controller, NO_PREFERENCE)

    # THEN
    assert theme_controller.current_theme is HIGH_CONTRAST_LIGHT_THEME


def test_the_high_contrast_choice_keeps_the_text_size(
    create_theme_controller: ControllerFactory,
) -> None:
    # GIVEN
    theme_controller = create_theme_controller()
    theme_controller.set_text_size(150)

    # WHEN
    theme_controller.set_preference(ThemePreference.HIGH_CONTRAST)

    # THEN
    assert theme_controller.current_theme.high_contrast
    assert theme_controller.current_theme.font_sizes.body == 21


@pytest.mark.skipif(
    not QT_FOLLOWS_THE_SYSTEM_CONTRAST, reason="Qt tells the system contrast from 6.10"
)
def test_the_system_contrast_comes_from_qt(
    qapp: QApplication, create_theme_controller: ControllerFactory
) -> None:
    # GIVEN
    theme_controller = create_theme_controller()
    hints = qapp.styleHints().accessibility()

    # WHEN
    hints.contrastPreferenceChanged.emit(Qt.ContrastPreference.HighContrast)

    # THEN
    assert theme_controller.current_theme.high_contrast


@pytest.mark.skipif(
    not QT_FOLLOWS_THE_SYSTEM_CONTRAST, reason="Qt tells the system contrast from 6.10"
)
def test_high_contrast_ends_when_qt_tells_the_system_no_longer_asks(
    qapp: QApplication, create_theme_controller: ControllerFactory
) -> None:
    # GIVEN
    theme_controller = create_theme_controller()
    hints = qapp.styleHints().accessibility()
    hints.contrastPreferenceChanged.emit(Qt.ContrastPreference.HighContrast)

    # WHEN
    hints.contrastPreferenceChanged.emit(Qt.ContrastPreference.NoPreference)

    # THEN
    assert not theme_controller.current_theme.high_contrast


def test_without_a_system_contrast_from_qt_there_is_no_high_contrast() -> None:
    # GIVEN
    system_contrast = SystemContrast(object())

    # WHEN
    system_contrast.stop()

    # THEN
    assert system_contrast.hints is None
    assert not system_contrast.high_contrast


def test_without_a_system_contrast_from_qt_only_the_choice_brings_high_contrast(
    qtbot: QtBot,
) -> None:
    # GIVEN
    system_contrast = SystemContrast(object())

    # WHEN
    with qtbot.waitSignal(system_contrast.changed) as changed:
        system_contrast.follow(HIGH_CONTRAST)

    # THEN
    assert changed.args == [True]


@pytest.mark.parametrize(
    ("preference", "high_contrast"),
    [(HIGH_CONTRAST, True), (NO_PREFERENCE, False), (None, False)],
)
def test_only_the_high_contrast_preference_counts_as_high_contrast(
    preference: object, high_contrast: bool
) -> None:
    # WHEN
    found = is_high_contrast(preference)

    # THEN
    assert found is high_contrast
