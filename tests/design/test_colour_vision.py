import pytest
from PySide6.QtCore import Qt

from colour_vision import ColourVision, simulated
from contrast_checks import LARGE_TEXT_AND_INTERFACE_MINIMUM_RATIO, contrast_ratio
from lacis.design.tokens import Theme
from lacis.graph.drawing import SHAPES, EdgeKind, GraphEdge
from lacis.signals.signal import Severity
from lacis.ui.graph_view import RING_COUNTS, edge_pen, ring_pen
from themes import THEMES

LINE_COLOURS = ("graph_edge", "high_severity", "medium_severity", "low_severity", "identity")
SHAPE_COLOURS = ("company", "person", "address", "establishment", "foreign_company")
LARGE_SHAPE_MINIMUM_RATIO = 2.5


def seen_contrast(theme: Theme, colour: str, vision: ColourVision) -> float:
    colours = theme.colours

    return contrast_ratio(
        simulated(getattr(colours, colour), vision), simulated(colours.graph_background, vision)
    )


def test_the_simulation_moves_reds() -> None:
    # WHEN
    seen = simulated("#ff0000", ColourVision.PROTANOPIA)

    # THEN
    assert seen != "#ff0000"


@pytest.mark.parametrize("vision", list(ColourVision), ids=str)
@pytest.mark.parametrize("grey", ["#ffffff", "#000000", "#808080"])
def test_the_simulation_keeps_greys(vision: ColourVision, grey: str) -> None:
    # WHEN
    seen = simulated(grey, vision)

    # THEN
    assert seen == grey


@pytest.mark.parametrize("colour", LINE_COLOURS)
@pytest.mark.parametrize("vision", list(ColourVision), ids=str)
@pytest.mark.parametrize("theme", THEMES, ids=lambda theme: theme.name)
def test_the_lines_of_the_graph_stay_visible_without_full_colour_vision(
    theme: Theme, vision: ColourVision, colour: str
) -> None:
    # WHEN
    contrast = seen_contrast(theme, colour, vision)

    # THEN
    assert contrast >= LARGE_TEXT_AND_INTERFACE_MINIMUM_RATIO


@pytest.mark.parametrize("colour", SHAPE_COLOURS)
@pytest.mark.parametrize("vision", list(ColourVision), ids=str)
@pytest.mark.parametrize("theme", THEMES, ids=lambda theme: theme.name)
def test_the_entities_of_the_graph_stay_visible_without_full_colour_vision(
    theme: Theme, vision: ColourVision, colour: str
) -> None:
    # WHEN
    contrast = seen_contrast(theme, colour, vision)

    # THEN
    assert contrast >= LARGE_SHAPE_MINIMUM_RATIO


def test_each_kind_of_entity_has_its_own_shape() -> None:
    # WHEN
    shapes = set(SHAPES.values())

    # THEN
    assert len(shapes) == len(SHAPES)


def test_each_severity_is_told_by_its_ring_and_not_only_by_its_colour() -> None:
    # GIVEN
    colours = THEMES[0].colours

    # WHEN
    signatures = {
        (RING_COUNTS[severity], ring_pen(colours, severity).style()) for severity in Severity
    }

    # THEN
    assert len(signatures) == len(Severity)
    assert ring_pen(colours, Severity.LOW).style() == Qt.PenStyle.CustomDashLine


def test_each_kind_of_link_is_told_by_its_line_and_not_only_by_its_colour() -> None:
    # GIVEN
    colours = THEMES[0].colours
    edges = [GraphEdge(kind.value, kind, "source", "target", "") for kind in EdgeKind]

    # WHEN
    signatures = {
        (
            edge_pen(colours, edge.kind).widthF(),
            edge_pen(colours, edge.kind).style(),
            edge.has_arrow,
        )
        for edge in edges
    }

    # THEN
    assert len(signatures) == len(EdgeKind)
