import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from package_versions import is_valid_version, package_version
from prepare_debian_source import RECIPE_DIRECTORY, changelog, main, prepare
from qt_imports import imported_qt_modules

REPOSITORY = Path(__file__).resolve().parent.parent
RELEASED_AT = datetime(2026, 11, 12, 16, 0, tzinfo=UTC)
RULES = "export SETUPTOOLS_SCM_PRETEND_VERSION = @PYTHON_VERSION@\n"


def write_recipe(root: Path) -> None:
    (root / RECIPE_DIRECTORY).mkdir(parents=True)
    (root / RECIPE_DIRECTORY / "control").write_text("Source: lacis\n", encoding="utf-8")
    (root / RECIPE_DIRECTORY / "rules").write_text(RULES, encoding="utf-8")


def test_the_changelog_names_the_version_and_the_date() -> None:
    # WHEN
    entry = changelog("0.1.0", RELEASED_AT)

    # THEN
    assert entry == (
        "lacis (0.1.0) unstable; urgency=medium\n"
        "\n"
        "  * Lacis 0.1.0, described in the release notes at\n"
        "    https://github.com/c4seus/lacis/releases\n"
        "\n"
        " -- c4seus <c4seus@proton.me>  Thu, 12 Nov 2026 16:00:00 +0000\n"
    )


def test_the_changelog_of_a_long_version_stays_within_80_columns() -> None:
    # WHEN
    lines = changelog("0.1.dev67+g1a2b3c4.d20261112", RELEASED_AT).splitlines()

    # THEN
    assert max(len(line) for line in lines) <= 80


def test_the_source_directory_is_the_recipe_with_its_changelog(tmp_path: Path) -> None:
    # GIVEN
    write_recipe(tmp_path)
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "stale").write_text("", encoding="utf-8")

    # WHEN
    source = prepare(tmp_path, "0.1.0", RELEASED_AT)

    # THEN
    assert sorted(path.name for path in source.iterdir()) == ["changelog", "control", "rules"]
    assert (source / "changelog").read_text(encoding="utf-8").startswith("lacis (0.1.0)")


def test_the_rules_give_hatch_vcs_the_python_version_instead_of_the_debian_one(
    tmp_path: Path,
) -> None:
    # GIVEN
    write_recipe(tmp_path)

    # WHEN
    source = prepare(tmp_path, "0.1.0rc2.dev2+ga42fc78", RELEASED_AT)

    # THEN
    rules = (source / "rules").read_text(encoding="utf-8")
    assert rules == "export SETUPTOOLS_SCM_PRETEND_VERSION = 0.1.0rc2.dev2+ga42fc78\n"


def test_pybuild_cannot_guess_the_python_version_after_a_release_candidate() -> None:
    # WHEN
    debian_version = package_version("0.1.0rc2.dev2+ga42fc78")

    # THEN
    assert debian_version == "0.1.0~rc2~dev2+ga42fc78"
    assert not is_valid_version(debian_version.replace("~", "-", 1))


def test_the_rules_of_the_repository_receive_the_python_version() -> None:
    # WHEN
    rules = (REPOSITORY / RECIPE_DIRECTORY / "rules").read_text(encoding="utf-8")

    # THEN
    assert RULES in rules


def test_the_command_takes_the_version_with_or_without_its_v(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # GIVEN
    write_recipe(tmp_path)

    # WHEN
    status = main(tmp_path, ["v0.1.0rc1"], {"SOURCE_DATE_EPOCH": "0"})

    # THEN
    assert status == 0
    assert capsys.readouterr().out == "debian: lacis 0.1.0~rc1\n"


def test_the_command_requires_a_version(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # GIVEN
    write_recipe(tmp_path)

    # WHEN
    status = main(tmp_path, [], {})

    # THEN
    assert status == 2
    assert capsys.readouterr().out.startswith("usage:")


@pytest.mark.parametrize("version", ["", "unknown", "v", "0.1.0 ", "0.1.0-1"])
def test_an_invalid_version_stops_before_writing_anything(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], version: str
) -> None:
    # GIVEN
    (tmp_path / RECIPE_DIRECTORY).mkdir(parents=True)

    # WHEN
    status = main(tmp_path, [version], {})

    # THEN
    assert status == 2
    assert not (tmp_path / "debian").exists()
    message = capsys.readouterr().out
    assert message.startswith("invalid version ")
    assert "python3-hatchling and python3-hatch-vcs" in message


@pytest.mark.parametrize(
    "version",
    ["0.1.0", "v1.0.0", "0.1.0rc1", "1.2.0.post1", "0.1.dev67+g1a2b3c4.d20261112"],
)
def test_every_version_hatchling_gives_is_accepted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], version: str
) -> None:
    # GIVEN
    write_recipe(tmp_path)

    # WHEN
    status = main(tmp_path, [version], {"SOURCE_DATE_EPOCH": "0"})

    # THEN
    assert status == 0
    assert (tmp_path / "debian" / "changelog").is_file()


def test_the_package_depends_on_every_qt_module_that_lacis_imports() -> None:
    # GIVEN
    control = (REPOSITORY / RECIPE_DIRECTORY / "control").read_text(encoding="utf-8")
    declared = set(re.findall(r"python3-pyside6\.qt(\w+) \(>= 6\.8\)", control))

    # WHEN
    imported = imported_qt_modules("src")

    # THEN
    assert imported == declared == {"core", "gui", "svg", "widgets"}


def test_the_package_depends_on_the_other_libraries_of_lacis() -> None:
    # WHEN
    control = (REPOSITORY / RECIPE_DIRECTORY / "control").read_text(encoding="utf-8")

    # THEN
    for dependency in ("python3-httpx", "python3-markdown", "weasyprint"):
        assert f" {dependency}," in control


def test_weasyprint_is_known_to_debian_under_its_own_name() -> None:
    # WHEN
    overrides = (REPOSITORY / RECIPE_DIRECTORY / "py3dist-overrides").read_text(encoding="utf-8")

    # THEN
    assert "weasyprint weasyprint" in overrides.splitlines()


def test_the_debian_tests_install_every_qt_module_that_the_tests_import() -> None:
    # GIVEN
    control = (REPOSITORY / RECIPE_DIRECTORY / "control").read_text(encoding="utf-8")
    workflow = (REPOSITORY / ".github" / "workflows" / "debian-package.yml").read_text(
        encoding="utf-8"
    )

    # WHEN
    installed = set(re.findall(r"python3-pyside6\.qt(\w+)", control + workflow))

    # THEN
    assert imported_qt_modules("tests", "scripts") <= installed
    assert "test" in installed
