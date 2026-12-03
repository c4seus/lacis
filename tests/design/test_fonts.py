from pathlib import Path

import pytest
from PySide6.QtGui import QFont, QFontDatabase, QFontInfo
from PySide6.QtWidgets import QApplication

from lacis.design import fonts
from lacis.design.fonts import (
    BUNDLED_FONT_FILES,
    FONT_DIRECTORY,
    FontLoadingError,
    application_font,
    load_bundled_fonts,
    system_text_scale,
)
from lacis.design.tokens import FontSizes


@pytest.mark.parametrize("font_file", BUNDLED_FONT_FILES)
def test_the_bundled_font_files_are_in_the_package(font_file: str) -> None:
    # WHEN
    path = FONT_DIRECTORY / font_file

    # THEN
    assert path.is_file()


def test_the_font_license_is_shipped_with_the_fonts() -> None:
    # WHEN
    license_text = (FONT_DIRECTORY / "OFL.txt").read_text(encoding="utf-8")

    # THEN
    assert "SIL Open Font License" in license_text


def test_loading_the_bundled_fonts_provides_inter(qapp: QApplication) -> None:
    # WHEN
    families = load_bundled_fonts()

    # THEN
    assert "Inter" in families
    assert "Inter" in QFontDatabase.families()


def test_inter_is_available_in_the_three_weights_of_the_tokens(qapp: QApplication) -> None:
    # WHEN
    load_bundled_fonts()

    # THEN
    available_styles = set(QFontDatabase.styles("Inter"))
    assert {"Regular", "Medium", "SemiBold"} <= available_styles


def test_the_application_font_is_inter_at_the_body_size(qapp: QApplication) -> None:
    # GIVEN
    load_bundled_fonts()

    # WHEN
    font = application_font()

    # THEN
    assert QFontInfo(font).family() == "Inter"
    assert font.pixelSize() == FontSizes().body


def test_a_missing_font_file_is_reported(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # GIVEN
    monkeypatch.setattr(fonts, "FONT_DIRECTORY", tmp_path)

    # WHEN
    with pytest.raises(FontLoadingError) as refusal:
        load_bundled_fonts()

    # THEN
    assert "Inter-Regular.ttf" in str(refusal.value)


def test_the_application_font_follows_the_given_sizes(qapp: QApplication) -> None:
    # WHEN
    font = application_font(FontSizes().scaled(2))

    # THEN
    assert font.pixelSize() == 28


def pixel_font(pixel_size: int) -> QFont:
    font = QFont()
    font.setPixelSize(pixel_size)

    return font


@pytest.mark.parametrize(("pixel_size", "scale"), [(30, 2.0), (18, 1.2)])
def test_a_larger_system_font_enlarges_the_text(
    qapp: QApplication, pixel_size: int, scale: float
) -> None:
    # WHEN
    found = system_text_scale(pixel_font(pixel_size))

    # THEN
    assert found == scale


@pytest.mark.parametrize("pixel_size", [15, 12])
def test_a_usual_or_smaller_system_font_keeps_the_text_as_designed(
    qapp: QApplication, pixel_size: int
) -> None:
    # WHEN
    scale = system_text_scale(pixel_font(pixel_size))

    # THEN
    assert scale == 1.0


def test_without_a_system_font_the_text_keeps_its_design(qapp: QApplication) -> None:
    # WHEN
    scale = system_text_scale()

    # THEN
    assert scale == 1.0
