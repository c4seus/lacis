from pathlib import Path

import pytest

from check_test_steps import findings_in, main

GIVEN = "    # GIVEN\n"
WHEN = "    # WHEN\n"
THEN = "    # THEN\n"
BLANK = "\n"


def written_test(*lines: str) -> str:
    return "def test_something() -> None:\n" + "".join(lines)


def problems_of(source: str) -> list[str]:
    return [problem for _line, _name, problem in findings_in(source)]


def test_a_test_with_its_three_steps_is_accepted() -> None:
    # GIVEN
    source = written_test(
        GIVEN, "    value = 1\n", BLANK, WHEN, "    total = value + 1\n", BLANK, THEN
    )

    # WHEN
    problems = problems_of(source + "    assert total == 2\n")

    # THEN
    assert problems == []


def test_a_test_without_given_is_accepted() -> None:
    # GIVEN
    source = written_test(WHEN, "    total = 1 + 1\n", BLANK, THEN, "    assert total == 2\n")

    # WHEN
    problems = problems_of(source)

    # THEN
    assert problems == []


def test_a_test_without_its_steps_is_reported_with_its_line_and_name() -> None:
    # GIVEN
    source = "import os\n\n\n" + written_test("    assert os.sep\n")

    # WHEN
    findings = list(findings_in(source))

    # THEN
    assert findings == [
        (4, "test_something", "# WHEN is missing"),
        (4, "test_something", "# THEN is missing"),
    ]


def test_a_repeated_step_is_reported() -> None:
    # GIVEN
    source = written_test(WHEN, "    total = 1\n", BLANK, THEN, "    assert total\n", BLANK, THEN)

    # WHEN
    problems = problems_of(source + "    assert total == 1\n")

    # THEN
    assert problems == ["# THEN appears more than once"]


def test_steps_out_of_order_are_reported() -> None:
    # GIVEN
    source = written_test(WHEN, "    total = 1\n", GIVEN, "    value = 1\n", BLANK, THEN)

    # WHEN
    problems = problems_of(source + "    assert total == value\n")

    # THEN
    assert problems == ["the steps are not in the order GIVEN, WHEN, THEN"]


def test_code_before_the_first_step_is_reported() -> None:
    # GIVEN
    source = written_test("    value = 1\n", BLANK, WHEN, "    total = value\n", BLANK, THEN)

    # WHEN
    problems = problems_of(source + "    assert total\n")

    # THEN
    assert problems == ["code comes before the first step"]


def test_a_step_without_code_is_reported() -> None:
    # GIVEN
    source = written_test(GIVEN, WHEN, "    total = 1\n", BLANK, THEN, "    assert total\n")

    # WHEN
    problems = problems_of(source)

    # THEN
    assert problems == ["# GIVEN has no code"]


@pytest.mark.parametrize(
    ("lines", "step"),
    [
        ((GIVEN, "    value = 1\n", WHEN, "    total = value\n", BLANK, THEN), "# WHEN"),
        ((WHEN, "    total = 1\n", THEN), "# THEN"),
    ],
    ids=["when", "then"],
)
def test_a_step_after_code_without_a_blank_line_is_reported(
    lines: tuple[str, ...], step: str
) -> None:
    # GIVEN
    source = written_test(*lines)

    # WHEN
    problems = problems_of(source + "    assert total\n")

    # THEN
    assert problems == [f"{step} has no blank line before it"]


def test_a_step_inside_a_block_is_reported() -> None:
    # GIVEN
    source = written_test(
        WHEN, "    for value in (1, 2):\n", "        # THEN\n", "        assert value\n"
    )

    # WHEN
    problems = problems_of(source)

    # THEN
    assert problems == ["# THEN is not at the first level of the test", "# THEN is missing"]


def test_a_decorated_test_counts_its_decorators_as_its_first_line() -> None:
    # GIVEN
    source = written_test(
        WHEN, "    @staticmethod\n", "    def inner() -> int:\n", "        return 1\n", BLANK, THEN
    )

    # WHEN
    problems = problems_of(source + "    assert inner()\n")

    # THEN
    assert problems == []


def test_helpers_of_the_tests_are_not_checked() -> None:
    # GIVEN
    source = "def written(value: int) -> int:\n    return value\n"

    # WHEN
    problems = problems_of(source)

    # THEN
    assert problems == []


def test_main_checks_every_folder_of_the_tests_and_fails_on_a_problem(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # GIVEN
    folder = tmp_path / "tests" / "ui" / "deeper"
    folder.mkdir(parents=True)
    (folder / "test_module.py").write_text(written_test("    assert True\n"), encoding="utf-8")

    # WHEN
    status = main(tmp_path)

    # THEN
    printed = capsys.readouterr().out.splitlines()
    assert status == 1
    path = Path("tests", "ui", "deeper", "test_module.py")
    assert printed[0] == f"{path}:1: test_something: # WHEN is missing"
    assert printed[-1].startswith("2 problem(s) in the steps of the tests.")


def test_main_checks_the_tests_at_the_top_of_the_tests_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # GIVEN
    folder = tmp_path / "tests"
    folder.mkdir()
    (folder / "test_module.py").write_text(written_test("    assert True\n"), encoding="utf-8")

    # WHEN
    status = main(tmp_path)

    # THEN
    printed = capsys.readouterr().out.splitlines()
    assert status == 1
    path = Path("tests", "test_module.py")
    assert printed[0] == f"{path}:1: test_something: # WHEN is missing"


def test_main_passes_on_well_written_tests(tmp_path: Path) -> None:
    # GIVEN
    folder = tmp_path / "tests" / "ui"
    folder.mkdir(parents=True)
    source = written_test(WHEN, "    total = 1\n", BLANK, THEN, "    assert total\n")
    (folder / "test_module.py").write_text(source, encoding="utf-8")

    # WHEN
    status = main(tmp_path)

    # THEN
    assert status == 0


def test_main_leaves_the_helpers_of_the_tests_alone(tmp_path: Path) -> None:
    # GIVEN
    folder = tmp_path / "tests" / "ui"
    folder.mkdir(parents=True)
    (folder / "helpers.py").write_text(written_test("    assert True\n"), encoding="utf-8")

    # WHEN
    status = main(tmp_path)

    # THEN
    assert status == 0
