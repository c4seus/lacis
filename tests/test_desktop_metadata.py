import configparser
import re
import tomllib
from pathlib import Path
from xml.etree import ElementTree

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QImage

from lacis.product import APPLICATION_ID

REPOSITORY = Path(__file__).resolve().parent.parent
LINUX_DIRECTORY = REPOSITORY / "packaging" / "linux"
DESKTOP_ENTRY = LINUX_DIRECTORY / f"{APPLICATION_ID}.desktop"
METAINFO = LINUX_DIRECTORY / f"{APPLICATION_ID}.metainfo.xml"
SCREENSHOT_PREFIX = "https://raw.githubusercontent.com/c4seus/lacis/main/"
PACKAGE_HOMEPAGES = {
    "debian/control": re.compile(r"^Homepage: (\S+)$", re.MULTILINE),
    "arch/PKGBUILD.in": re.compile(r"^url='([^']+)'$", re.MULTILINE),
    "fedora/lacis.spec.in": re.compile(r"^URL:\s+(\S+)$", re.MULTILINE),
}


def desktop_entry() -> configparser.SectionProxy:
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str  # type: ignore[assignment,method-assign]
    parser.read(DESKTOP_ENTRY, encoding="utf-8")

    return parser["Desktop Entry"]


def project() -> dict[str, object]:
    with (REPOSITORY / "pyproject.toml").open("rb") as file:
        table: dict[str, object] = tomllib.load(file)["project"]

    return table


def test_the_desktop_entry_launches_the_command_with_the_application_icon() -> None:
    # GIVEN
    scripts = project()["scripts"]
    assert isinstance(scripts, dict)

    # WHEN
    entry = desktop_entry()

    # THEN
    assert entry["Exec"] in scripts
    assert entry["Icon"] == APPLICATION_ID
    assert entry["Name"] == "Lacis"
    assert entry["StartupWMClass"] == "Lacis"
    assert entry["Comment[fr]"].startswith("Cartographier les entreprises françaises")


def test_the_metainfo_describes_the_same_application() -> None:
    # WHEN
    component = ElementTree.parse(METAINFO).getroot()

    # THEN
    assert component.findtext("id") == APPLICATION_ID
    assert component.findtext("launchable") == DESKTOP_ENTRY.name
    assert component.findtext("project_license") == project()["license"]
    assert component.findtext("name") == desktop_entry()["Name"]
    assert component.findtext("provides/binary") == desktop_entry()["Exec"]


def project_urls() -> dict[str, str]:
    urls = project()["urls"]
    assert isinstance(urls, dict)

    return urls


def test_the_metainfo_links_the_website_the_guide_and_the_repository() -> None:
    # GIVEN
    urls = project_urls()

    # WHEN
    links = {
        url.attrib["type"]: url.text
        for url in ElementTree.parse(METAINFO).getroot().findall("url")
    }

    # THEN
    assert links == {
        "homepage": urls["Homepage"],
        "help": urls["Documentation"],
        "bugtracker": urls["Issues"],
        "vcs-browser": urls["Repository"],
    }


@pytest.mark.parametrize(("path", "homepage"), PACKAGE_HOMEPAGES.items())
def test_every_package_points_to_the_website(path: str, homepage: re.Pattern[str]) -> None:
    # GIVEN
    text = (REPOSITORY / "packaging" / path).read_text(encoding="utf-8")

    # WHEN
    found = homepage.search(text)

    # THEN
    assert found is not None
    assert found[1] == project_urls()["Homepage"]


def test_the_screenshots_are_in_the_repository_at_their_declared_size() -> None:
    # WHEN
    images = ElementTree.parse(METAINFO).getroot().findall("screenshots/screenshot/image")

    # THEN
    assert len(images) == 2

    for image in images:
        address = image.text or ""
        assert address.startswith(SCREENSHOT_PREFIX)
        screenshot = QImage(str(REPOSITORY / address.removeprefix(SCREENSHOT_PREFIX)))
        assert screenshot.size() == QSize(int(image.attrib["width"]), int(image.attrib["height"]))


def test_every_release_is_listed_newest_first() -> None:
    # WHEN
    releases = ElementTree.parse(METAINFO).getroot().findall("releases/release")

    # THEN
    versions = [
        tuple(int(part) for part in release.attrib["version"].split(".")) for release in releases
    ]
    dates = [release.attrib["date"] for release in releases]
    assert versions[-1] == (0, 1, 0)
    assert versions == sorted(versions, reverse=True)
    assert dates == sorted(dates, reverse=True)
