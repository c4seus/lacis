import re
from dataclasses import fields

import pytest

from lacis.design import tokens
from lacis.design.tokens import (
    DARK_THEME,
    LIGHT_THEME,
    Colours,
    FontSizes,
    Spacing,
    Theme,
)
from themes import THEMES

HEXADECIMAL_COLOUR = re.compile(r"#[0-9a-f]{6}")


def test_the_tests_check_every_theme() -> None:
    # WHEN
    defined = [value for value in vars(tokens).values() if isinstance(value, Theme)]

    # THEN
    assert sorted(theme.name for theme in defined) == sorted(theme.name for theme in THEMES)


@pytest.mark.parametrize("theme", THEMES, ids=lambda theme: theme.name)
def test_every_colour_is_a_lowercase_hexadecimal_colour(theme: Theme) -> None:
    # WHEN
    colours = [getattr(theme.colours, colour_field.name) for colour_field in fields(Colours)]

    # THEN
    assert [colour for colour in colours if not HEXADECIMAL_COLOUR.fullmatch(colour)] == []


@pytest.mark.parametrize(
    ("theme", "background", "surface", "text", "accent"),
    [
        (LIGHT_THEME, "#f4f5f7", "#ffffff", "#171a1f", "#2f55d4"),
        (DARK_THEME, "#0f1115", "#171a20", "#e8eaee", "#7c9cff"),
    ],
    ids=["light", "dark"],
)
def test_the_main_colours_match_the_design_target(
    theme: Theme, background: str, surface: str, text: str, accent: str
) -> None:
    # WHEN
    colours = theme.colours

    # THEN
    assert (colours.background, colours.surface, colours.text, colours.accent) == (
        background,
        surface,
        text,
        accent,
    )


@pytest.mark.parametrize("theme", THEMES, ids=lambda theme: theme.name)
def test_entity_kinds_have_distinct_colours_in_each_theme(theme: Theme) -> None:
    # WHEN
    kind_colours = [
        theme.colours.company,
        theme.colours.person,
        theme.colours.address,
        theme.colours.establishment,
        theme.colours.foreign_company,
        theme.colours.identity,
    ]

    # THEN
    assert len(set(kind_colours)) == len(kind_colours)


def test_both_themes_share_spacing_radii_and_typography() -> None:
    # WHEN
    light, dark = (
        (theme.spacing, theme.radii, theme.font_sizes, theme.font_weights)
        for theme in (LIGHT_THEME, DARK_THEME)
    )

    # THEN
    assert light == dark


@pytest.mark.parametrize(
    "scale", [LIGHT_THEME.spacing, LIGHT_THEME.font_sizes], ids=["spacing", "font sizes"]
)
def test_spacing_and_font_sizes_grow_with_their_step(scale: Spacing | FontSizes) -> None:
    # WHEN
    values = [getattr(scale, field.name) for field in fields(scale)]

    # THEN
    assert values == sorted(values)


@pytest.mark.parametrize(
    ("scale", "sizes"),
    [
        (2, FontSizes(24, 26, 28, 32, 38, 48)),
        (1.25, FontSizes(15, 16, 18, 20, 24, 30)),
        (0, FontSizes(1, 1, 1, 1, 1, 1)),
    ],
)
def test_font_sizes_scale_and_round_to_whole_pixels(scale: float, sizes: FontSizes) -> None:
    # WHEN
    scaled = FontSizes().scaled(scale)

    # THEN
    assert scaled == sizes


def test_a_theme_keeps_its_colours_when_its_text_grows() -> None:
    # WHEN
    larger = DARK_THEME.with_text_scale(1.5)

    # THEN
    assert larger.colours == DARK_THEME.colours
    assert larger.font_sizes.body == 21
    assert larger.with_text_scale(1) == DARK_THEME


def test_a_theme_at_its_designed_size_is_the_same_theme() -> None:
    # WHEN
    theme = LIGHT_THEME.with_text_scale(1)

    # THEN
    assert theme is LIGHT_THEME
