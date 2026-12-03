from PySide6.QtWidgets import QApplication, QLabel
from pytestqt.qtbot import QtBot


def test_qt_widgets_run_without_a_display(qtbot: QtBot) -> None:
    # GIVEN
    label = QLabel("Lacis")
    qtbot.addWidget(label)

    # WHEN
    label.show()

    # THEN
    assert label.isVisible()


def test_tests_run_on_a_full_hd_offscreen_screen(qapp: QApplication) -> None:
    # WHEN
    screen_size = qapp.primaryScreen().size()

    # THEN
    assert (screen_size.width(), screen_size.height()) == (1920, 1080)
