import re
import tomllib
from pathlib import Path

from workflows import workflow_jobs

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


def test_linux_runs_the_tests_on_every_supported_python() -> None:
    assert supported_versions() == ["3.12", "3.13", "3.14"]
    assert versions_tested_on("ubuntu-latest") == supported_versions()


def test_windows_runs_the_tests_on_the_oldest_supported_python_only() -> None:
    assert versions_tested_on("windows-latest") == supported_versions()[:1]
