import io
import re
import sys
import tokenize
from bisect import bisect_right
from collections.abc import Iterator
from pathlib import Path

SCANNED_DIRECTORY = "src"
IMITATIONS = ("fake_api.py", "fake_plumbers.py", "fictional_records.py")
NO_BREAK_ESCAPE = "\\u00a0"
NORMAL_SPACE_BEFORE = re.compile(r"(?<=[^\s=<>!+\-*/,(|&]) (?=[:;?!](?:[\s\"'»*]|$)|»)")
NORMAL_SPACE_AFTER = re.compile(r"(?<=«) ")


def string_prefix(token: tokenize.TokenInfo) -> str:
    return token.string[: token.string.index(token.string[-1])]


def is_raw(token: tokenize.TokenInfo) -> bool:
    return token.type == tokenize.STRING and "r" in string_prefix(token).lower()


def line_offsets(source: str) -> list[int]:
    offsets = [0]

    for line in source.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))

    return offsets


def text_spans(source: str) -> Iterator[tuple[int, int]]:
    offsets = line_offsets(source)
    kinds = {tokenize.STRING, tokenize.FSTRING_MIDDLE}

    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type in kinds and not is_raw(token):
            start = offsets[token.start[0] - 1] + token.start[1]
            end = offsets[token.end[0] - 1] + token.end[1]
            yield start, end


def misplaced_spaces(source: str, start: int, end: int) -> list[int]:
    found = [
        *NORMAL_SPACE_BEFORE.finditer(source, start, end),
        *NORMAL_SPACE_AFTER.finditer(source, start, end),
    ]

    return sorted(match.start() for match in found)


def positions_in(source: str) -> list[int]:
    return [
        position
        for start, end in text_spans(source)
        for position in misplaced_spaces(source, start, end)
    ]


def findings_in(source: str) -> Iterator[tuple[int, str]]:
    offsets = line_offsets(source)
    lines = source.splitlines()
    numbers = sorted({bisect_right(offsets, position) for position in positions_in(source)})

    for number in numbers:
        yield number, lines[number - 1].strip()


def corrected(source: str) -> str:
    positions = positions_in(source)
    text = source

    for position in sorted(positions, reverse=True):
        text = text[:position] + NO_BREAK_ESCAPE + text[position + 1 :]

    return text


def checked_files(root: Path) -> Iterator[Path]:
    for path in sorted((root / SCANNED_DIRECTORY).rglob("*.py")):
        if path.name not in IMITATIONS:
            yield path


def main(root: Path, arguments: list[str]) -> int:
    if arguments == ["--fix"]:
        for path in checked_files(root):
            source = path.read_text(encoding="utf-8")
            path.write_text(corrected(source), encoding="utf-8")

        return 0
    findings = [
        f"{path.relative_to(root)}:{line}: {text}"
        for path in checked_files(root)
        for line, text in findings_in(path.read_text(encoding="utf-8"))
    ]

    for finding in findings:
        print(finding)

    if findings:
        print(
            f"{len(findings)} text(s) with a normal space around French punctuation. Put a "
            "no-break space (\\u00a0) before : ; ? ! » and after «, or run "
            "`python scripts/check_french_typography.py --fix` (see CONTRIBUTING.md)."
        )

        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main(Path.cwd(), sys.argv[1:]))
