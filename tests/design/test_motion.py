from collections.abc import Callable, Iterator
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from lacis.design import motion
from lacis.design.motion import (
    REDUCED_MOTION_SETTING_KEY,
    UI_EFFECTS,
    MotionController,
    is_reduced_motion,
    motion_hints_of,
)

REDUCED_MOTION = SimpleNamespace(name="ReducedMotion")
NO_PREFERENCE = SimpleNamespace(name="NoPreference")
QT_TELLS_THE_SYSTEM_MOTION = hasattr(Qt, "MotionPreference")
ANIMATED_MENU = Qt.UIEffect.UI_AnimateMenu

ControllerFactory = Callable[[], MotionController]


@pytest.fixture
def create_motion_controller(
    qapp: QApplication, settings: QSettings
) -> Iterator[ControllerFactory]:
    created: list[MotionController] = []

    def create() -> MotionController:
        controller = MotionController(qapp, settings)
        created.append(controller)

        return controller

    yield create

    for controller in created:
        controller.stop()


@pytest.fixture
def animated_menus() -> Iterator[None]:
    effects = (Qt.UIEffect.UI_General, ANIMATED_MENU)
    enabled = {effect: QApplication.isEffectEnabled(effect) for effect in effects}

    for effect in effects:
        QApplication.setEffectEnabled(effect, True)
    yield

    for effect, was_enabled in enabled.items():
        QApplication.setEffectEnabled(effect, was_enabled)


def test_motion_is_kept_by_default(create_motion_controller: ControllerFactory) -> None:
    # WHEN
    controller = create_motion_controller()

    # THEN
    assert not controller.chosen
    assert not controller.reduced


def test_choosing_reduced_motion_turns_the_effects_of_qt_off(
    qtbot: QtBot, animated_menus: None, create_motion_controller: ControllerFactory
) -> None:
    # GIVEN
    controller = create_motion_controller()

    # WHEN
    with qtbot.waitSignal(controller.reduced_changed) as reduced:
        controller.set_chosen(True)

    # THEN
    assert reduced.args == [True]
    assert controller.reduced
    assert not any(QApplication.isEffectEnabled(effect) for effect in UI_EFFECTS)


def test_choosing_motion_again_turns_the_effects_of_qt_back_on(
    animated_menus: None, create_motion_controller: ControllerFactory
) -> None:
    # GIVEN
    controller = create_motion_controller()
    controller.set_chosen(True)

    # WHEN
    controller.set_chosen(False)

    # THEN
    assert QApplication.isEffectEnabled(ANIMATED_MENU)


def test_stopping_the_controller_turns_the_effects_of_qt_back_on(
    animated_menus: None, create_motion_controller: ControllerFactory
) -> None:
    # GIVEN
    controller = create_motion_controller()
    controller.set_chosen(True)

    # WHEN
    controller.stop()

    # THEN
    assert QApplication.isEffectEnabled(ANIMATED_MENU)


def test_choosing_the_same_motion_again_changes_nothing(
    qtbot: QtBot, create_motion_controller: ControllerFactory
) -> None:
    # GIVEN
    controller = create_motion_controller()

    # WHEN
    with qtbot.assertNotEmitted(controller.reduced_changed):
        controller.set_chosen(False)

    # THEN
    assert not controller.reduced


def test_the_choice_stays_in_place_after_a_restart(
    settings: QSettings, create_motion_controller: ControllerFactory
) -> None:
    # GIVEN
    create_motion_controller().set_chosen(True)

    # WHEN
    restarted_controller = create_motion_controller()

    # THEN
    assert settings.value(REDUCED_MOTION_SETTING_KEY, type=bool) is True
    assert restarted_controller.reduced


def test_the_system_can_ask_for_reduced_motion(
    create_motion_controller: ControllerFactory,
) -> None:
    # GIVEN
    controller = create_motion_controller()

    # WHEN
    controller.follow_system(REDUCED_MOTION)

    # THEN
    assert controller.system_reduced
    assert controller.reduced


def test_the_choice_keeps_motion_reduced_when_the_system_no_longer_asks(
    create_motion_controller: ControllerFactory,
) -> None:
    # GIVEN
    controller = create_motion_controller()
    controller.follow_system(REDUCED_MOTION)
    controller.set_chosen(True)

    # WHEN
    controller.follow_system(NO_PREFERENCE)

    # THEN
    assert controller.reduced


def test_motion_comes_back_when_neither_the_choice_nor_the_system_asks(
    create_motion_controller: ControllerFactory,
) -> None:
    # GIVEN
    controller = create_motion_controller()
    controller.set_chosen(True)
    controller.follow_system(NO_PREFERENCE)

    # WHEN
    controller.set_chosen(False)

    # THEN
    assert not controller.reduced


@pytest.mark.skipif(not QT_TELLS_THE_SYSTEM_MOTION, reason="Qt tells the system motion lately")
def test_the_system_motion_comes_from_qt(
    qapp: QApplication, create_motion_controller: ControllerFactory
) -> None:
    # GIVEN
    controller = create_motion_controller()
    hints = qapp.styleHints().accessibility()

    # WHEN
    hints.motionPreferenceChanged.emit(Qt.MotionPreference.ReducedMotion)

    # THEN
    assert controller.reduced


@pytest.mark.skipif(not QT_TELLS_THE_SYSTEM_MOTION, reason="Qt tells the system motion lately")
def test_motion_comes_back_when_the_system_no_longer_asks_qt_to_reduce_it(
    qapp: QApplication, create_motion_controller: ControllerFactory
) -> None:
    # GIVEN
    controller = create_motion_controller()
    hints = qapp.styleHints().accessibility()
    hints.motionPreferenceChanged.emit(Qt.MotionPreference.ReducedMotion)

    # WHEN
    hints.motionPreferenceChanged.emit(Qt.MotionPreference.NoPreference)

    # THEN
    assert not controller.reduced


@pytest.mark.parametrize(
    "style_hints",
    [object(), SimpleNamespace(accessibility=SimpleNamespace)],
    ids=["no accessibility", "no motion preference"],
)
def test_style_hints_without_motion_give_no_motion_hints(style_hints: object) -> None:
    # WHEN
    hints = motion_hints_of(style_hints)

    # THEN
    assert hints is None


def test_without_a_system_motion_from_qt_only_the_choice_counts(
    monkeypatch: pytest.MonkeyPatch, create_motion_controller: ControllerFactory
) -> None:
    # GIVEN
    monkeypatch.setattr(motion, "motion_hints_of", lambda style_hints: None)
    controller = create_motion_controller()

    # WHEN
    controller.set_chosen(True)

    # THEN
    assert controller.hints is None
    assert controller.reduced


@pytest.mark.parametrize(
    ("preference", "reduced"), [(REDUCED_MOTION, True), (NO_PREFERENCE, False), (None, False)]
)
def test_only_the_reduced_preference_counts_as_reduced_motion(
    preference: object, reduced: bool
) -> None:
    # WHEN
    found = is_reduced_motion(preference)

    # THEN
    assert found is reduced
