import re
import tomllib
from pathlib import Path

from workflows import WORKFLOWS, workflow_jobs

PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"
PYTHON_CLASSIFIER = "Programming Language :: Python :: "
PYTHON_VERSIONS = re.compile(r"python-version: \[(?P<versions>[^\]]+)\]")
EXCLUDED_PAIR = re.compile(
    r'- operating-system: (?P<system>\S+)\n\s+python-version: "(?P<version>[\d.]+)"'
)


def supported_versions() -> list[str]:
    classifiers = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["classifiers"]

    return [
        classifier.removeprefix(PYTHON_CLASSIFIER)
        for classifier in classifiers
        if classifier.startswith(PYTHON_CLASSIFIER) and "." in classifier
    ]


def versions_tested_on(system: str) -> list[str]:
    tests = workflow_jobs("ci.yml")["tests"]
    found = PYTHON_VERSIONS.search(tests)
    assert found is not None
    versions = [version.strip().strip('"') for version in found["versions"].split(",")]
    excluded = {
        pair["version"] for pair in EXCLUDED_PAIR.finditer(tests) if pair["system"] == system
    }

    return [version for version in versions if version not in excluded]


def test_the_supported_python_versions_are_3_12_to_3_14() -> None:
    # WHEN
    versions = supported_versions()

    # THEN
    assert versions == ["3.12", "3.13", "3.14"]


def test_linux_runs_the_tests_on_every_supported_python() -> None:
    # WHEN
    versions = versions_tested_on("ubuntu-latest")

    # THEN
    assert versions == supported_versions()


def test_windows_runs_the_tests_on_the_oldest_supported_python_only() -> None:
    # WHEN
    versions = versions_tested_on("windows-latest")

    # THEN
    assert versions == supported_versions()[:1]


def test_ci_passed_waits_for_every_other_job() -> None:
    # GIVEN
    jobs = workflow_jobs("ci.yml")

    # WHEN
    needs = re.findall(r"^      - (\S+)$", jobs["ci-passed"], re.MULTILINE)

    # THEN
    assert sorted(needs) == sorted(name for name in jobs if name != "ci-passed")


def test_a_pull_request_builds_the_windows_installer_only_when_its_inputs_change() -> None:
    # GIVEN
    gate = "if: needs.windows-installer-inputs.outputs.changed == 'true'\n"

    # WHEN
    jobs = workflow_jobs("ci.yml")

    # THEN
    assert "python scripts/windows_installer_inputs.py" in jobs["windows-installer-inputs"]
    assert "if: github.event_name == 'pull_request'\n" in jobs["windows-installer-inputs"]
    assert (
        "changed: ${{ steps.pull-request.outputs.changed || 'true' }}\n"
        in (jobs["windows-installer-inputs"])
    )
    assert gate in jobs["windows-installer"]


def test_every_apt_update_on_a_runner_first_drops_the_microsoft_sources() -> None:
    # GIVEN
    lines = [
        line.strip()
        for path in sorted(WORKFLOWS.glob("*.yml"))
        for line in path.read_text(encoding="utf-8").splitlines()
    ]

    # WHEN
    preceding = [
        lines[index - 1] for index, line in enumerate(lines) if line == "sudo apt-get update"
    ]

    # THEN
    assert len(preceding) == 3
    assert set(preceding) == {
        "grep -rl packages.microsoft.com /etc/apt/sources.list.d "
        "| xargs --no-run-if-empty sudo rm --"
    }
