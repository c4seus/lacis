from pathlib import Path

import pytest

from check_blank_lines import corrected, findings_in, main

CROWDED = "def written(rows):\n    total = 0\n    for row in rows:\n        total += row\n"
SPACED = "def written(rows):\n    total = 0\n\n    for row in rows:\n        total += row\n"


@pytest.mark.parametrize(
    "block",
    [
        "for row in rows:\n        pass\n",
        "while rows:\n        rows.pop()\n",
        "if rows:\n        pass\n",
        "with open(rows) as handle:\n        pass\n",
        "try:\n        pass\n    except ValueError:\n        pass\n",
        "match rows:\n        case []:\n            pass\n",
        "return rows\n",
    ],
    ids=["for", "while", "if", "with", "try", "match", "return"],
)
def test_every_block_and_return_needs_a_blank_line_after_a_statement(block: str) -> None:
    # GIVEN
    source = f"def written(rows):\n    total = 0\n    {block}"

    # WHEN
    found = list(findings_in(source))

    # THEN
    assert found == [3]


def test_a_block_after_a_blank_line_is_accepted() -> None:
    # WHEN
    found = list(findings_in(SPACED))

    # THEN
    assert found == []


def test_a_block_that_opens_its_parent_block_is_accepted() -> None:
    # GIVEN
    source = "def written(rows):\n    for row in rows:\n        if row:\n            pass\n"

    # WHEN
    found = list(findings_in(source))

    # THEN
    assert found == []


@pytest.mark.parametrize(
    "source",
    [
        "for row in rows:\n    total = 0\n    if total:\n        pass\n",
        "if rows:\n    pass\nelse:\n    total = 0\n    if total:\n        pass\n",
        "try:\n    pass\nexcept ValueError:\n    total = 0\n    if total:\n        pass\n",
        "try:\n    pass\nfinally:\n    total = 0\n    if total:\n        pass\n",
        "match rows:\n    case []:\n        total = 0\n        if total:\n            pass\n",
    ],
    ids=["loop", "else", "except", "finally", "case"],
)
def test_blocks_are_checked_at_every_level(source: str) -> None:
    # WHEN
    found = list(findings_in(source))

    # THEN
    assert len(found) == 1


def test_a_return_after_a_block_needs_a_blank_line() -> None:
    # GIVEN
    source = "def written(rows):\n    for row in rows:\n        pass\n    return rows\n"

    # WHEN
    found = list(findings_in(source))

    # THEN
    assert found == [4]


def test_a_return_that_opens_its_block_is_accepted() -> None:
    # GIVEN
    source = "def written(rows):\n    if rows:\n        return rows\n\n    return []\n"

    # WHEN
    found = list(findings_in(source))

    # THEN
    assert found == []


def test_a_comment_between_a_statement_and_a_block_does_not_replace_the_blank_line() -> None:
    # GIVEN
    source = "def written(rows):\n    total = 0\n    # WHEN\n    for row in rows:\n        pass\n"

    # WHEN
    found = list(findings_in(source))

    # THEN
    assert found == [4]


def test_a_statement_after_a_block_needs_no_blank_line() -> None:
    # GIVEN
    source = "def written(rows):\n    for row in rows:\n        pass\n    rows.clear()\n"

    # WHEN
    found = list(findings_in(source))

    # THEN
    assert found == []


def test_the_fix_puts_the_blank_line_right_after_the_statement() -> None:
    # GIVEN
    source = "def written(rows):\n    total = 0\n    # WHEN\n    for row in rows:\n        pass\n"

    # WHEN
    fixed = corrected(source)

    # THEN
    assert fixed == (
        "def written(rows):\n    total = 0\n\n    # WHEN\n    for row in rows:\n        pass\n"
    )


def test_the_fix_leaves_a_spaced_source_as_it_is() -> None:
    # WHEN
    fixed = corrected(SPACED)

    # THEN
    assert fixed == SPACED


def write_module(root: Path, folder: str, source: str) -> Path:
    directory = root / folder
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "module.py"
    path.write_text(source, encoding="utf-8")

    return path


@pytest.mark.parametrize("folder", ["scripts", "src/lacis", "tests/ui"])
def test_main_checks_the_scripts_the_source_and_the_tests(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], folder: str
) -> None:
    # GIVEN
    write_module(tmp_path, folder, CROWDED)

    # WHEN
    status = main(tmp_path, [])

    # THEN
    printed = capsys.readouterr().out.splitlines()
    assert status == 1
    path = Path(folder, "module.py")
    assert printed[0] == (
        f"{path}:3: a block or a return follows a statement without a blank line"
    )
    assert printed[-1].startswith("1 block(s) or return(s) without a blank line before them.")


def test_main_passes_on_spaced_code(tmp_path: Path) -> None:
    # GIVEN
    write_module(tmp_path, "src", SPACED)

    # WHEN
    status = main(tmp_path, [])

    # THEN
    assert status == 0


def test_main_leaves_the_other_folders_alone(tmp_path: Path) -> None:
    # GIVEN
    write_module(tmp_path, "site", CROWDED)

    # WHEN
    status = main(tmp_path, [])

    # THEN
    assert status == 0


def test_main_fixes_the_files_when_asked(tmp_path: Path) -> None:
    # GIVEN
    path = write_module(tmp_path, "src", CROWDED)

    # WHEN
    status = main(tmp_path, ["--fix"])

    # THEN
    assert status == 0
    assert path.read_text(encoding="utf-8") == SPACED
