import ast
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def ignored_names() -> list[str]:
    settings = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    names: list[str] = settings["tool"]["vulture"]["ignore_names"]

    return names


def assigned_names() -> set[str]:
    names: set[str] = set()

    for path in (ROOT / "src").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store):
                names.add(node.attr)
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                names.add(node.id)

    return names


def test_every_name_that_vulture_ignores_is_still_assigned_in_the_source() -> None:
    # GIVEN
    ignored = ignored_names()

    # WHEN
    assigned = assigned_names()

    # THEN
    assert [name for name in ignored if name not in assigned] == []


def test_vulture_skips_the_overrides() -> None:
    # WHEN
    settings = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    # THEN
    assert settings["tool"]["vulture"]["ignore_decorators"] == ["@override"]
