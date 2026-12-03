import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from PySide6.QtCore import QRect, QSize
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

import take_screenshots
from lacis.collectors import http_client
from lacis.design.theme_controller import ThemePreference
from lacis.graph import expansion
from lacis.signals import recomputation
from lacis.storage import homonym_decisions, investigations
from lacis.ui.main_window import DEFAULT_SIZE
from take_screenshots import (
    FROZEN_MOMENT,
    SCENES,
    SITE_SCREENSHOTS,
    THEMES,
    TIME_ZONE,
    cropped,
    frozen_clock,
    instant_demo_environment,
    main,
    readme_image,
    readme_screenshot,
    released_version,
    save_image,
    site_screenshot,
    time_zone,
)

REPOSITORY = Path(__file__).resolve().parent.parent
METAINFO = REPOSITORY / "packaging/linux/io.github.c4seus.lacis.metainfo.xml"
CHANGELOG_TEXT = """# Changelog

## [Unreleased]

### Added

- A feature still in development.

## [0.2.0] - 2027-01-04

### Added

- A released feature.

## [0.1.0] - 2026-11-13

### Added

- The first release.
"""
UNRELEASED_CHANGELOG = """# Changelog

## [Unreleased]

### Added

- The first feature.
"""


def expected_screenshots() -> list[str]:
    expected = []

    for scene in SCENES:
        for theme in THEMES:
            expected.append(site_screenshot(scene.name, theme).as_posix())

            if scene.readme_name is not None:
                expected.append(readme_screenshot(scene.readme_name, theme).as_posix())

    return expected


def test_every_screenshot_of_the_website_comes_from_a_scene() -> None:
    # WHEN
    committed = sorted(
        path.relative_to(REPOSITORY).as_posix()
        for path in (REPOSITORY / SITE_SCREENSHOTS).iterdir()
    )

    # THEN
    assert committed == made_screenshots()


def made_screenshots() -> list[str]:
    return sorted(
        site_screenshot(scene.name, theme).as_posix() for scene in SCENES for theme in THEMES
    )


def test_every_screenshot_of_the_website_is_shown_on_a_page() -> None:
    # WHEN
    pages = "".join(
        page.read_text(encoding="utf-8")
        for page in (REPOSITORY / "site/src/content/docs").rglob("*.md*")
    )

    # THEN
    assert [shot for shot in made_screenshots() if Path(shot).name not in pages] == []


def test_the_readme_and_the_appstream_metadata_show_the_screenshots_of_the_demo() -> None:
    # GIVEN
    readme = (REPOSITORY / "README.md").read_text(encoding="utf-8")
    metainfo = METAINFO.read_text(encoding="utf-8")

    # WHEN
    shown = [scene.readme_name for scene in SCENES if scene.readme_name is not None]

    # THEN
    for name in shown:
        assert readme_screenshot(name, ThemePreference.LIGHT).as_posix() in readme

        for theme in THEMES:
            assert readme_screenshot(name, theme).as_posix() in metainfo


def test_the_screenshots_show_the_last_released_version() -> None:
    # WHEN
    version = released_version(CHANGELOG_TEXT)

    # THEN
    assert version == "0.2.0"


def test_a_changelog_without_release_has_no_version_to_show() -> None:
    # WHEN
    with pytest.raises(ValueError, match="no released version") as refusal:
        released_version(UNRELEASED_CHANGELOG)

    # THEN
    assert str(refusal.value) == "The changelog has no released version yet"


def test_the_screenshots_of_a_scene_are_named_after_it_and_its_theme() -> None:
    # WHEN
    screenshots = expected_screenshots()

    # THEN
    assert screenshots == [
        "site/src/assets/screenshots/new-investigation-light.webp",
        "site/src/assets/screenshots/new-investigation-dark.webp",
        "site/src/assets/screenshots/register-search-light.webp",
        "site/src/assets/screenshots/register-search-dark.webp",
        "site/src/assets/screenshots/homonym-review-light.webp",
        "site/src/assets/screenshots/homonym-review-dark.webp",
        "site/src/assets/screenshots/unexpanded-leads-light.webp",
        "site/src/assets/screenshots/unexpanded-leads-dark.webp",
        "site/src/assets/screenshots/main-window-light.webp",
        "docs/images/screenshot-light.png",
        "site/src/assets/screenshots/main-window-dark.webp",
        "docs/images/screenshot-dark.png",
        "site/src/assets/screenshots/graph-light.webp",
        "site/src/assets/screenshots/graph-dark.webp",
        "site/src/assets/screenshots/warning-signal-light.webp",
        "site/src/assets/screenshots/warning-signal-dark.webp",
        "site/src/assets/screenshots/bodacc-notices-light.webp",
        "site/src/assets/screenshots/bodacc-notices-dark.webp",
        "site/src/assets/screenshots/provenance-light.webp",
        "site/src/assets/screenshots/provenance-dark.webp",
        "site/src/assets/screenshots/foreign-entity-light.webp",
        "site/src/assets/screenshots/foreign-entity-dark.webp",
        "site/src/assets/screenshots/collection-log-light.webp",
        "site/src/assets/screenshots/collection-log-dark.webp",
        "site/src/assets/screenshots/keyboard-shortcuts-light.webp",
        "site/src/assets/screenshots/keyboard-shortcuts-dark.webp",
    ]


def test_the_screenshots_only_show_the_fictitious_data_of_the_demo() -> None:
    # WHEN
    environment = instant_demo_environment()

    # THEN
    assert environment.demo
    assert isinstance(environment.transport, httpx.MockTransport)


def test_the_clock_of_the_demo_is_frozen() -> None:
    # WHEN
    with frozen_clock():
        moments = {
            http_client.current_time(),
            expansion.current_time(),
            recomputation.utc_now(),
            homonym_decisions.current_time(),
            investigations.current_time(),
        }

    # THEN
    assert moments == {FROZEN_MOMENT}


def test_the_clock_of_the_demo_is_given_back_afterwards() -> None:
    # GIVEN
    with frozen_clock():
        pass

    # WHEN
    moment = expansion.current_time()

    # THEN
    assert datetime.now(UTC) - moment < timedelta(minutes=1)


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="the time zone is fixed on Windows")
def test_the_demo_runs_in_the_time_zone_of_paris_then_gives_the_zone_back() -> None:
    # GIVEN
    zone_before = os.environ.get("TZ")

    # WHEN
    with time_zone(TIME_ZONE):
        assert FROZEN_MOMENT.astimezone().utcoffset() == timedelta(hours=1)

    # THEN
    assert os.environ.get("TZ") == zone_before


def test_the_readme_gets_the_screenshot_at_the_default_size_of_the_window() -> None:
    # GIVEN
    image = QImage(DEFAULT_SIZE * 2, QImage.Format.Format_RGB32)
    image.setDevicePixelRatio(2)

    # WHEN
    readme = readme_image(image)

    # THEN
    assert readme.size() == DEFAULT_SIZE
    assert readme.devicePixelRatio() == 1


@pytest.mark.parametrize(
    ("area", "size"),
    [(QRect(10, 20, 300, 100), QSize(600, 200)), (None, DEFAULT_SIZE * 2)],
    ids=["area", "whole window"],
)
def test_a_scene_keeps_only_its_area_at_the_scale_of_the_screen(
    area: QRect | None, size: QSize
) -> None:
    # GIVEN
    image = QImage(DEFAULT_SIZE * 2, QImage.Format.Format_RGB32)
    image.setDevicePixelRatio(2)

    # WHEN
    kept = cropped(image, area)

    # THEN
    assert kept.size() == size


def test_an_image_that_cannot_be_written_stops_the_screenshots(tmp_path: Path) -> None:
    # GIVEN
    image = QImage(QSize(4, 4), QImage.Format.Format_RGB32)

    # WHEN
    with pytest.raises(OSError, match="Cannot write") as refusal:
        save_image(image, tmp_path / "screenshot.unknown")

    # THEN
    assert str(refusal.value).startswith(f"Cannot write {tmp_path / 'screenshot.unknown'}: ")


def test_the_screenshots_need_qt_to_write_webp(
    qapp: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # GIVEN
    (tmp_path / "CHANGELOG.md").write_text(CHANGELOG_TEXT, encoding="utf-8")
    monkeypatch.setattr(take_screenshots, "can_write_webp", lambda: False)

    # WHEN
    status = main(tmp_path)

    # THEN
    assert status == 1
    assert "cannot write WebP" in capsys.readouterr().out
    assert not (tmp_path / "site").exists()


def test_the_demo_writes_every_screenshot_of_the_site_and_the_readme(
    qapp: QApplication, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # GIVEN
    if not take_screenshots.can_write_webp():
        pytest.skip("this Qt has no WebP writer")
    (tmp_path / "CHANGELOG.md").write_text(CHANGELOG_TEXT, encoding="utf-8")

    # WHEN
    status = main(tmp_path)

    # THEN
    assert status == 0
    assert capsys.readouterr().out.split() == expected_screenshots()

    for theme in THEMES:
        site_image = tmp_path / site_screenshot("main-window", theme)
        readme_image_path = tmp_path / readme_screenshot("screenshot", theme)
        assert site_image.read_bytes()[8:16] == b"WEBPVP8L"
        assert QImage(str(site_image)).size() == DEFAULT_SIZE
        assert QImage(str(readme_image_path)).size() == DEFAULT_SIZE
    light, dark = (tmp_path / site_screenshot("main-window", theme) for theme in THEMES)
    assert light.read_bytes() != dark.read_bytes()
