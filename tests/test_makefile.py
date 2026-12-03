import re
from pathlib import Path

import pytest

from workflows import workflow_jobs

MAKEFILE = Path(__file__).resolve().parent.parent / "Makefile"
CONTRIBUTING = MAKEFILE.parent / "CONTRIBUTING.md"
RULE = re.compile(r"^([a-z][a-z-]*):")
PLATFORM_TARGETS = ("deb", "rpm", "arch", "windows")
WEBSITE_TARGETS = ("site", "site-preview")


def makefile() -> str:
    return MAKEFILE.read_text(encoding="utf-8")


def phony_targets() -> list[str]:
    found = re.search(r"^\.PHONY: (.+)$", makefile().replace("\\\n", " "), re.MULTILINE)
    assert found is not None

    return found.group(1).split()


def summarized_targets() -> list[str]:
    return re.findall(r'^\t@echo "  ([a-z-]+) ', makefile(), re.MULTILINE)


def recipes() -> dict[str, list[str]]:
    rules: dict[str, list[str]] = {}
    current: list[str] | None = None

    for line in makefile().splitlines():
        rule = RULE.match(line)

        if rule is not None:
            current = rules.setdefault(rule.group(1), [])
        elif line.startswith("\t") and current is not None:
            current.append(line.strip())
        else:
            current = None

    return rules


def test_no_recipe_hides_the_failure_of_a_command_behind_a_pipe() -> None:
    # WHEN
    piped = [line for lines in recipes().values() for line in lines if " | " in line]

    # THEN
    assert piped == []


def test_make_arch_fails_on_a_namcap_error() -> None:
    # WHEN
    arch = recipes()["arch"]

    # THEN
    assert '! grep -q " E: " build/arch/namcap.txt' in arch


@pytest.mark.parametrize("target", PLATFORM_TARGETS)
def test_every_platform_target_stops_early_with_a_message_elsewhere(target: str) -> None:
    # WHEN
    recipe = recipes()[target]

    # THEN
    assert recipe[0].startswith("@")
    assert f'"make {target} needs' in " ".join(recipe[:3])


def test_every_website_target_checks_the_version_of_node_of_the_website_first() -> None:
    # WHEN
    first_lines = [recipes()[target][0] for target in WEBSITE_TARGETS]

    # THEN
    assert first_lines == ["@$(CHECK_SITE_NODE)"] * len(WEBSITE_TARGETS)


def test_the_website_installs_its_dependencies_after_checking_node() -> None:
    # WHEN
    content = makefile()

    # THEN
    assert "\nSITE_NODE := $(shell cat site/.node-version)\n" in content
    assert "\t@$(CHECK_SITE_NODE)\n\tnpm --prefix site ci\n" in content


def test_make_deb_lints_only_the_package_it_has_just_built() -> None:
    # WHEN
    lint = [line for line in recipes()["deb"] if line.startswith("lintian")]

    # THEN
    assert lint == [
        'lintian --fail-on error "dist/lacis_$$(dpkg-parsechangelog --show-field Version)_all.deb"'
    ]


def test_make_alone_prints_the_summary_of_the_targets() -> None:
    # WHEN
    help_recipe = recipes()["help"]

    # THEN
    assert re.search(r"^\.DEFAULT_GOAL := help$", makefile(), re.MULTILINE)
    assert help_recipe[0] == '@echo "Usage: make TARGET"'


def test_every_target_is_phony() -> None:
    # WHEN
    targets = recipes()

    # THEN
    assert sorted(targets) == sorted(phony_targets())


def test_every_target_is_in_the_summary() -> None:
    # WHEN
    summarized = summarized_targets()

    # THEN
    assert sorted(summarized) == sorted(set(phony_targets()) - {"help"})


def test_the_contributing_guide_describes_every_target() -> None:
    # GIVEN
    guide = CONTRIBUTING.read_text(encoding="utf-8")

    # WHEN
    described = re.findall(r"^\| `make ([a-z-]+)` \|", guide, re.MULTILINE)

    # THEN
    assert sorted(described) == sorted(set(phony_targets()) - {"help"})


def test_make_lint_looks_for_dead_code_in_the_source_alone() -> None:
    # WHEN
    lint = recipes()["lint"]

    # THEN
    assert "vulture src" in lint


def test_make_lint_looks_for_duplicated_code_in_the_source_alone() -> None:
    # WHEN
    lint = recipes()["lint"]

    # THEN
    assert "pylint --disable=all --enable=duplicate-code --score=n src" in lint


def test_the_ci_runs_every_check_of_make_lint() -> None:
    # GIVEN
    checks = [command.replace("$(PYTHON)", "python") for command in recipes()["lint"]]

    # WHEN
    ci_commands = [
        command.replace(" --output-format=github", "")
        for command in re.findall(r"^\s+run: (.+)$", workflow_jobs("ci.yml")["lint"], re.MULTILINE)
    ]

    # THEN
    assert [check for check in checks if check not in ci_commands] == []
