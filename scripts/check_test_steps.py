import ast
import io
import sys
import tokenize
from collections.abc import Iterator
from pathlib import Path

TESTS_DIRECTORY = "tests"
STEPS = ("# GIVEN", "# WHEN", "# THEN")
REQUIRED_STEPS = ("# WHEN", "# THEN")
SPACED_STEPS = ("# WHEN", "# THEN")


def comment_columns(source: str) -> dict[int, tuple[int, str]]:
    return {
        token.start[0]: (token.start[1], token.string)
        for token in tokenize.generate_tokens(io.StringIO(source).readline)
        if token.type == tokenize.COMMENT
    }


def test_functions(tree: ast.Module) -> Iterator[ast.FunctionDef | ast.AsyncFunctionDef]:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name.startswith(
            "test"
        ):
            yield node


def first_line(statement: ast.stmt) -> int:
    decorators: list[ast.expr] = getattr(statement, "decorator_list", [])

    return min([statement.lineno, *(decorator.lineno for decorator in decorators)])


def step_problems(
    function: ast.FunctionDef | ast.AsyncFunctionDef,
    comments: dict[int, tuple[int, str]],
    lines: list[str],
) -> Iterator[str]:
    column = function.body[0].col_offset
    body_end = function.end_lineno or function.lineno
    found: list[tuple[int, str]] = []

    for line in range(function.lineno, body_end + 1):
        if line not in comments or comments[line][1] not in STEPS:
            continue

        if comments[line][0] != column:
            yield f"{comments[line][1]} is not at the first level of the test"
            continue
        found.append((line, comments[line][1]))
    steps = [step for _line, step in found]

    for step in REQUIRED_STEPS:
        if step not in steps:
            yield f"{step} is missing"

    for step in STEPS:
        if steps.count(step) > 1:
            yield f"{step} appears more than once"

    if steps != sorted(steps, key=STEPS.index):
        yield "the steps are not in the order GIVEN, WHEN, THEN"
    marker_lines = [line for line, _step in found]
    statement_lines = [first_line(statement) for statement in function.body]

    if marker_lines and statement_lines[0] < marker_lines[0]:
        yield "code comes before the first step"

    for position, (line, step) in enumerate(found):
        following = marker_lines[position + 1] if position + 1 < len(found) else body_end + 1

        if not any(line < statement < following for statement in statement_lines):
            yield f"{step} has no code"

        if (
            step in SPACED_STEPS
            and any(statement < line for statement in statement_lines)
            and lines[line - 2].strip()
        ):
            yield f"{step} has no blank line before it"


def findings_in(source: str) -> Iterator[tuple[int, str, str]]:
    comments = comment_columns(source)
    lines = source.splitlines()

    for function in test_functions(ast.parse(source)):
        for problem in step_problems(function, comments, lines):
            yield function.lineno, function.name, problem


def checked_files(root: Path) -> Iterator[Path]:
    yield from sorted((root / TESTS_DIRECTORY).rglob("test_*.py"))


def main(root: Path) -> int:
    findings = [
        f"{path.relative_to(root)}:{line}: {name}: {problem}"
        for path in checked_files(root)
        for line, name, problem in findings_in(path.read_text(encoding="utf-8"))
    ]

    for finding in findings:
        print(finding)

    if findings:
        print(
            f"{len(findings)} problem(s) in the steps of the tests. Every test is written as "
            "# GIVEN, # WHEN, # THEN (see CONTRIBUTING.md)."
        )

        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main(Path.cwd()))
