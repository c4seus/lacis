import ast
import io
import sys
import tokenize
from collections.abc import Iterable, Iterator
from pathlib import Path

ALLOWED_DIRECTIVES = ("# type: ignore", "# noqa", "# pragma: no cover")
TEST_STEPS = ("# GIVEN", "# WHEN", "# THEN")
TESTS_DIRECTORY = "tests"
SCANNED_DIRECTORIES = ("src", TESTS_DIRECTORY, "scripts")


def test_function_lines(source: str) -> set[int]:
    return {
        line
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        and node.name.startswith("test")
        for line in range(node.lineno, (node.end_lineno or node.lineno) + 1)
    }


def comment_lines(source: str, steps_allowed: bool = False) -> Iterator[tuple[int, str]]:
    step_lines = test_function_lines(source) if steps_allowed else set()

    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type != tokenize.COMMENT:
            continue

        if token.start[0] == 1 and token.string.startswith("#!"):
            continue

        if token.string.startswith(ALLOWED_DIRECTIVES):
            continue
        alone = not token.line[: token.start[1]].strip()

        if token.string in TEST_STEPS and alone and token.start[0] in step_lines:
            continue
        yield token.start[0], token.string


def python_files(root: Path, directories: Iterable[str]) -> Iterator[Path]:
    for directory in directories:
        yield from sorted((root / directory).rglob("*.py"))


def is_test_file(root: Path, path: Path) -> bool:
    return path.relative_to(root).parts[0] == TESTS_DIRECTORY


def main(root: Path) -> int:
    findings = [
        f"{path.relative_to(root)}:{line}: {comment}"
        for path in python_files(root, SCANNED_DIRECTORIES)
        for line, comment in comment_lines(
            path.read_text(encoding="utf-8"), is_test_file(root, path)
        )
    ]

    for finding in findings:
        print(finding)

    if findings:
        print(
            f"{len(findings)} comment(s) found. Lacis code carries no comments: "
            "rename or extract instead (see CONTRIBUTING.md)."
        )

        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main(Path.cwd()))
