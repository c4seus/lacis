from pathlib import Path

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QImage

from build_icons import (
    HICOLOR_SIZES,
    WINDOWS_ICON,
    WINDOWS_SIZES,
    RenderedIcon,
    encoded_size,
    hicolor_icon,
    icon_file,
    icon_images,
    main,
    outdated,
    same_pixels,
    scalable_icon,
)
from lacis.design.application_icon import rendered_application_icon

REPOSITORY = Path(__file__).resolve().parent.parent


def test_the_committed_icons_match_their_masters() -> None:
    # WHEN
    status = main(REPOSITORY, ["--check"])

    # THEN
    assert status == 0


@pytest.mark.parametrize("size", HICOLOR_SIZES)
def test_every_hicolor_size_is_committed_at_its_size(size: int) -> None:
    # WHEN
    image = QImage(str(REPOSITORY / hicolor_icon(size)))

    # THEN
    assert image.size() == QSize(size, size)


def test_the_hicolor_icons_follow_the_layout_of_the_icon_theme() -> None:
    # WHEN
    paths = (hicolor_icon(48).as_posix(), scalable_icon().as_posix())

    # THEN
    assert paths == (
        "packaging/icons/hicolor/48x48/apps/io.github.c4seus.lacis.png",
        "packaging/icons/hicolor/scalable/apps/io.github.c4seus.lacis.svg",
    )


def test_the_windows_icon_holds_every_size_up_to_256() -> None:
    # WHEN
    icons = icon_images((REPOSITORY / WINDOWS_ICON).read_bytes())

    # THEN
    assert [icon.size for icon in icons] == list(WINDOWS_SIZES)
    assert all(icon.image.size() == QSize(icon.size, icon.size) for icon in icons)


def test_an_icon_file_round_trips_its_images() -> None:
    # GIVEN
    rendered = [RenderedIcon(size, rendered_application_icon(size)) for size in (16, 256)]

    # WHEN
    read = icon_images(icon_file(rendered))

    # THEN
    assert [icon.size for icon in read] == [16, 256]
    assert all(
        same_pixels(original.image, copy.image)
        for original, copy in zip(rendered, read, strict=True)
    )


@pytest.mark.parametrize(("size", "encoded"), [(255, 255), (256, 0)])
def test_an_icon_size_is_encoded_on_one_byte_where_256_is_zero(size: int, encoded: int) -> None:
    # WHEN
    found = encoded_size(size)

    # THEN
    assert found == encoded


def test_images_of_different_sizes_differ() -> None:
    # GIVEN
    small = rendered_application_icon(16)

    # WHEN
    same = same_pixels(small, rendered_application_icon(24))

    # THEN
    assert not same


def test_images_of_different_colours_differ() -> None:
    # GIVEN
    small = rendered_application_icon(16)
    altered = small.copy()
    altered.fill(0)

    # WHEN
    same = same_pixels(small, altered)

    # THEN
    assert not same


def test_building_writes_every_icon_and_the_check_then_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # WHEN
    status = main(tmp_path, [])

    # THEN
    assert status == 0
    printed = capsys.readouterr().out.splitlines()
    assert len(printed) == len(HICOLOR_SIZES) + 2
    assert printed[-1] == "packaging/windows/lacis.ico"
    assert outdated(tmp_path) == []


def test_the_check_names_every_stale_icon(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # GIVEN
    main(tmp_path, [])
    stale = tmp_path / hicolor_icon(32)
    rendered_application_icon(16).scaled(32, 32).save(str(stale))
    (tmp_path / scalable_icon()).write_text("<svg/>", encoding="utf-8")
    (tmp_path / WINDOWS_ICON).write_bytes(icon_file([]))
    capsys.readouterr()

    # WHEN
    status = main(tmp_path, ["--check"])

    # THEN
    assert status == 1
    assert outdated(tmp_path) == [hicolor_icon(32), scalable_icon(), WINDOWS_ICON]
    assert capsys.readouterr().out.splitlines()[0] == (
        "packaging/icons/hicolor/32x32/apps/io.github.c4seus.lacis.png does not match its "
        "master: run python scripts/build_icons.py"
    )


def test_the_check_names_every_missing_icon(tmp_path: Path) -> None:
    # GIVEN
    main(tmp_path, [])
    (tmp_path / scalable_icon()).unlink()
    (tmp_path / WINDOWS_ICON).unlink()

    # WHEN
    missing = outdated(tmp_path)

    # THEN
    assert missing == [scalable_icon(), WINDOWS_ICON]
