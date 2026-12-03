from datetime import UTC, datetime

import pytest

from package_versions import build_date, is_valid_version, package_version


@pytest.mark.parametrize(
    ("python_version", "expected"),
    [
        ("0.1.0", "0.1.0"),
        ("0.1.0rc1", "0.1.0~rc1"),
        ("1.0.0a2", "1.0.0~a2"),
        ("1.0.0b1", "1.0.0~b1"),
        ("0.1.dev67+g1a2b3c4", "0.1~dev67+g1a2b3c4"),
        ("0.1.dev67+g1a2b3c4.d20261112", "0.1~dev67+g1a2b3c4.d20261112"),
        ("1.2.0.post1", "1.2.0.post1"),
    ],
)
def test_python_versions_become_package_versions_that_sort_the_same_way(
    python_version: str, expected: str
) -> None:
    # WHEN
    found = package_version(python_version)

    # THEN
    assert found == expected


@pytest.mark.parametrize(
    "version",
    ["0.1.0", "1.0.0", "0.1.0rc1", "1.2.0.post1", "0.1.dev67+g1a2b3c4.d20261112"],
)
def test_every_version_hatchling_gives_is_valid(version: str) -> None:
    # WHEN
    valid = is_valid_version(version)

    # THEN
    assert valid


@pytest.mark.parametrize("version", ["", "unknown", "v0.1.0", "0.1.0 ", "0.1.0-1"])
def test_anything_else_is_not_a_version(version: str) -> None:
    # WHEN
    valid = is_valid_version(version)

    # THEN
    assert not valid


def test_the_build_date_follows_source_date_epoch() -> None:
    # WHEN
    date = build_date({"SOURCE_DATE_EPOCH": "1794499200"})

    # THEN
    assert date == datetime(2026, 11, 12, 16, 0, tzinfo=UTC)


def test_the_build_date_is_in_utc_without_source_date_epoch() -> None:
    # WHEN
    date = build_date({})

    # THEN
    assert date.tzinfo is UTC
