import ast
import sys
from collections.abc import Iterator
from itertools import pairwise
from pathlib import Path

CHECKED_DIRECTORIES = ("scripts", "src", "tests")
BLOCKS = (
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.If,
    ast.With,
    ast.AsyncWith,
    ast.Try,
    ast.TryStar,
    ast.Match,
)
BODIES = ("body", "orelse", "finalbody")


def nested_blocks(statement: ast.stmt) -> Iterator[list[ast.stmt]]:
    for name in BODIES:
        body: list[ast.stmt] = getattr(statement, name, [])

        if body:
            yield body

    for handler in getattr(statement, "handlers", []):
        yield handler.body

    for case in getattr(statement, "cases", []):
        yield case.body


def statement_blocks(statements: list[ast.stmt]) -> Iterator[list[ast.stmt]]:
    yield statements

    for statement in statements:
        for block in nested_blocks(statement):
            yield from statement_blocks(block)


def crowded_blocks(source: str) -> list[tuple[int, int]]:
    lines = source.splitlines()
    crowded = []

    for block in statement_blocks(ast.parse(source).body):
        for previous, statement in pairwise(block):
            previous_end = previous.end_lineno or previous.lineno
            between = lines[previous_end : statement.lineno - 1]

            if isinstance(statement, BLOCKS) and all(line.strip() for line in between):
                crowded.append((previous_end, statement.lineno))
    return sorted(crowded)


def findings_in(source: str) -> Iterator[int]:
    for _previous_end, block_line in crowded_blocks(source):
        yield block_line


def corrected(source: str) -> str:
    lines = source.splitlines(keepends=True)

    for previous_end, _block_line in reversed(crowded_blocks(source)):
        lines.insert(previous_end, "\n")
    return "".join(lines)


def checked_files(root: Path) -> Iterator[Path]:
    for directory in CHECKED_DIRECTORIES:
        yield from sorted((root / directory).rglob("*.py"))


def main(root: Path, arguments: list[str]) -> int:
    if arguments == ["--fix"]:
        for path in checked_files(root):
            source = path.read_text(encoding="utf-8")
            path.write_text(corrected(source), encoding="utf-8")
        return 0

    findings = [
        f"{path.relative_to(root)}:{line}: a block follows a statement without a blank line"
        for path in checked_files(root)
        for line in findings_in(path.read_text(encoding="utf-8"))
    ]

    for finding in findings:
        print(finding)

    if findings:
        print(
            f"{len(findings)} block(s) without a blank line before them. Put a blank line "
            "between a statement and the for, while, if, with, try or match that follows it, "
            "or run `python scripts/check_blank_lines.py --fix` (see CONTRIBUTING.md)."
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(Path.cwd(), sys.argv[1:]))
