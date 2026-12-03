from pathlib import Path

import pytest

from check_no_comments import comment_lines, main


def test_comments_are_reported_with_their_line() -> None:
    # GIVEN
    source = "value = 1\n# explain the value\nother = 2  # trailing note\n"

    # WHEN
    comments = list(comment_lines(source))

    # THEN
    assert comments == [(2, "# explain the value"), (3, "# trailing note")]


def test_shebang_and_tool_directives_are_allowed() -> None:
    # GIVEN
    source = (
        "#!/usr/bin/env python3\n"
        "import thing  # type: ignore[import-not-found]\n"
        "value = 1  # noqa: E501\n"
        "if False:  # pragma: no cover\n"
        "    pass\n"
    )

    # WHEN
    comments = list(comment_lines(source))

    # THEN
    assert comments == []


def test_hash_inside_a_string_is_not_a_comment() -> None:
    # WHEN
    comments = list(comment_lines('color = "#ffffff"\n'))

    # THEN
    assert comments == []


def test_main_fails_when_a_comment_is_found(tmp_path: Path) -> None:
    # GIVEN
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "module.py").write_text("value = 1  # why\n", encoding="utf-8")

    # WHEN
    status = main(tmp_path)

    # THEN
    assert status == 1


def test_main_passes_on_clean_code(tmp_path: Path) -> None:
    # GIVEN
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "module.py").write_text("value = 1\n", encoding="utf-8")

    # WHEN
    status = main(tmp_path)

    # THEN
    assert status == 0


def test_the_steps_of_a_test_are_accepted_in_the_tests() -> None:
    # GIVEN
    source = (
        "def test_sum() -> None:\n    # WHEN\n    total = 1 + 1\n    # THEN\n    assert total\n"
    )

    # WHEN
    comments = list(comment_lines(source, steps_allowed=True))

    # THEN
    assert comments == []


def test_the_steps_are_comments_outside_the_tests() -> None:
    # GIVEN
    source = "def test_sum() -> None:\n    # WHEN\n    total = 1 + 1\n"

    # WHEN
    comments = list(comment_lines(source))

    # THEN
    assert comments == [(2, "# WHEN")]


@pytest.mark.parametrize(
    "source",
    [
        "def helper() -> int:\n    # GIVEN\n    return 1\n",
        "def test_sum() -> None:\n    # WHEN the sum\n    total = 1 + 1\n",
        "def test_sum() -> None:\n    total = 1 + 1  # WHEN\n",
        "# THEN\n",
    ],
    ids=["helper of the tests", "words after the step", "step after code", "module level"],
)
def test_a_step_is_a_comment_outside_the_first_lines_of_a_test(source: str) -> None:
    # WHEN
    comments = list(comment_lines(source, steps_allowed=True))

    # THEN
    assert len(comments) == 1


def test_main_accepts_the_steps_in_the_tests_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # GIVEN
    test_source = (
        "def test_sum() -> None:\n    # WHEN\n    total = 1\n    # THEN\n    assert total\n"
    )

    for directory in ("src", "tests"):
        (tmp_path / directory).mkdir()
    (tmp_path / "tests" / "test_module.py").write_text(test_source, encoding="utf-8")
    (tmp_path / "src" / "module.py").write_text("value = 1  # THEN\n", encoding="utf-8")

    # WHEN
    status = main(tmp_path)

    # THEN
    assert status == 1
    assert capsys.readouterr().out.splitlines()[0] == f"{Path('src', 'module.py')}:1: # THEN"
