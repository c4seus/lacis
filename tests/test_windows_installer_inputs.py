import subprocess
from pathlib import Path

import pytest

from windows_installer_inputs import USAGE_ERROR, installer_inputs_changed, main


@pytest.mark.parametrize(
    "paths",
    [
        ["src/lacis/graph.py"],
        ["pyproject.toml"],
        ["packaging/windows/lacis.iss"],
        ["scripts/build_windows_installer.py"],
        ["scripts/package_versions.py"],
        [".github/workflows/ci.yml"],
        [".github/workflows/windows-installer.yml"],
        ["tests/test_graph.py", "src/lacis/graph.py"],
    ],
)
def test_a_change_to_what_the_installer_is_built_from_rebuilds_it(paths: list[str]) -> None:
    # WHEN
    changed = installer_inputs_changed(paths)

    # THEN
    assert changed


@pytest.mark.parametrize(
    "paths",
    [
        ["tests/test_graph.py"],
        ["CONTRIBUTING.md", "CHANGELOG.md"],
        ["site/src/content/docs/index.md"],
        ["docs/versioning.md"],
        ["packaging/debian/control", "packaging/linux/lacis.1"],
        ["scripts/check_test_steps.py"],
        [".github/workflows/debian-package.yml"],
        [],
    ],
)
def test_a_change_outside_what_the_installer_is_built_from_does_not_rebuild_it(
    paths: list[str],
) -> None:
    # WHEN
    changed = installer_inputs_changed(paths)

    # THEN
    assert not changed


def run_git(directory: Path, *arguments: str) -> str:
    return subprocess.run(
        ["git", "-C", str(directory), *arguments], check=True, capture_output=True, text=True
    ).stdout.strip()


def commit_file(directory: Path, relative_path: str) -> str:
    path = directory / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(relative_path, encoding="utf-8")
    run_git(directory, "add", relative_path)
    run_git(directory, "commit", "-q", "-m", f"chore(1): Add {relative_path}")

    return run_git(directory, "rev-parse", "HEAD")


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    run_git(tmp_path, "init", "-q")
    run_git(tmp_path, "config", "user.name", "Tester")
    run_git(tmp_path, "config", "user.email", "tester@example.com")
    monkeypatch.chdir(tmp_path)

    return tmp_path


@pytest.mark.parametrize(
    ("changed_path", "output"),
    [("src/lacis/graph.py", "changed=true"), ("tests/test_graph.py", "changed=false")],
)
def test_main_writes_whether_the_installer_must_be_rebuilt(
    repository: Path, capsys: pytest.CaptureFixture[str], changed_path: str, output: str
) -> None:
    # GIVEN
    base = commit_file(repository, "README.md")
    head = commit_file(repository, changed_path)

    # WHEN
    status = main([base, head])

    # THEN
    assert status == 0
    assert capsys.readouterr().out == f"{output}\n"


def test_main_requires_a_base_and_a_head(capsys: pytest.CaptureFixture[str]) -> None:
    # WHEN
    status = main(["only-one"])

    # THEN
    assert status == USAGE_ERROR
    assert capsys.readouterr().out == "usage: windows_installer_inputs.py BASE HEAD\n"
