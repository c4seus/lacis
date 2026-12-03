import math
from typing import override

from PySide6.QtCore import QEvent, QLineF, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsItem,
    QGraphicsScene,
    QGraphicsView,
    QStyleOptionGraphicsItem,
    QWidget,
)

from lacis.design.icons import ColoursProvider
from lacis.design.tokens import FONT_FAMILIES, Colours
from lacis.graph.descriptions import entity_description, entity_summary, graph_description
from lacis.graph.drawing import EdgeKind, GraphDrawing, GraphEdge, GraphNode, NodeShape
from lacis.graph.filters import GraphFilter
from lacis.graph.navigation import Direction, linked_towards, starting_entity
from lacis.signals.signal import Severity
from lacis.storage.entities import EntityKind
from lacis.storage.verdicts import Verdict
from lacis.ui import announcements

GRAPH_ACCESSIBLE_NAME = "Graphe de l'enquête"
GRID_STEP = 18.0
GRID_DOT_RADIUS = 1.0
FIT_PADDING = 60.0
MAXIMUM_FIT_SCALE = 1.0
ZOOM_STEP = 1.25
MINIMUM_SCALE = 0.1
MAXIMUM_SCALE = 4.0
PAN_STEP = 60
MOVE_STEP = 10.0
PANNING_MARGIN = 3000.0
NO_LINK_TOWARDS_TEXT = "Aucune entité liée dans cette direction"
ARROW_DIRECTIONS = {
    Qt.Key.Key_Left: Direction.LEFT,
    Qt.Key.Key_Right: Direction.RIGHT,
    Qt.Key.Key_Up: Direction.UP,
    Qt.Key.Key_Down: Direction.DOWN,
}
ZOOM_IN_KEYS = {Qt.Key.Key_Plus, Qt.Key.Key_Equal}
ZOOM_OUT_KEYS = {Qt.Key.Key_Minus}
FIT_KEYS = {Qt.Key.Key_0}
BORDER_WIDTH = 2.0
CLOSED_FILL_OPACITY = 0.35
DASH_PATTERN = (3.0, 2.0)
LABEL_MARGIN = 7.0
LABEL_PADDING = 2.0
LABEL_BACKGROUND_OPACITY = 0.92
LABEL_PIXEL_SIZE = 12
SMALL_LABEL_PIXEL_SIZE = 10
RING_WIDTH = 3.0
RING_OFFSET = 3.0
RING_GAP = 1.5
RING_COUNTS = {Severity.HIGH: 2, Severity.MEDIUM: 1, Severity.LOW: 1}
LOW_RING_DASH_PATTERN = (1.5, 1.2)
SELECTION_OPACITY = 0.22
SELECTION_PADDING = 12.0
NOTE_MARKER_WIDTH = 9.0
NOTE_MARKER_HEIGHT = 11.0
NOTE_MARKER_FOLD = 3.0
NOTE_MARKER_PEN_WIDTH = 1.2
VERDICT_BADGE_RADIUS = 6.5
VERDICT_FONT_SIZE = 8.5
VERDICT_GLYPHS = {
    Verdict.TO_CHECK: "?",
    Verdict.SUSPECT: "!",
    Verdict.DISMISSED: "✕",
    Verdict.CONFIRMED: "✓",
}
EDGE_WIDTHS = {EdgeKind.DIRECTS: 1.6, EdgeKind.STRUCTURE: 1.0, EdgeKind.IDENTITY: 2.0}
IDENTITY_DASH_PATTERN = (3.0, 2.0)
ARROW_LENGTH = 8.0
ARROW_HALF_WIDTH = 4.0
EDGE_LABEL_PIXEL_SIZE = 10
EDGE_MARGIN = 4.0
BOUNDARY_STEPS = 24
RIGHT_ANGLE = 90.0
HALF_TURN = 180.0
HEXAGON_POINTS = ((-0.5, -1.0), (0.5, -1.0), (1.0, 0.0), (0.5, 1.0), (-0.5, 1.0), (-1.0, 0.0))
DIAMOND_POINTS = ((0.0, -1.0), (1.0, 0.0), (0.0, 1.0), (-1.0, 0.0))


def kind_colour(colours: Colours, kind: EntityKind) -> QColor:
    return QColor(getattr(colours, kind.value))


def polygon(points: tuple[tuple[float, float], ...], half_size: float) -> QPolygonF:
    return QPolygonF([QPointF(x * half_size, y * half_size) for x, y in points])


def shape_path(shape: NodeShape, size: float) -> QPainterPath:
    half_size = size / 2
    area = QRectF(-half_size, -half_size, size, size)
    path = QPainterPath()

    if shape is NodeShape.ROUNDED_SQUARE:
        path.addRoundedRect(area, size / 4, size / 4)
    elif shape is NodeShape.DIAMOND:
        path.addPolygon(polygon(DIAMOND_POINTS, half_size))
        path.closeSubpath()
    elif shape is NodeShape.HEXAGON:
        path.addPolygon(polygon(HEXAGON_POINTS, half_size))
        path.closeSubpath()
    else:
        path.addEllipse(area)

    return path


def label_font(kind: EntityKind) -> QFont:
    font = QFont(list(FONT_FAMILIES))

    if kind is EntityKind.ESTABLISHMENT:
        font.setPixelSize(SMALL_LABEL_PIXEL_SIZE)
        font.setWeight(QFont.Weight.Medium)
    else:
        font.setPixelSize(LABEL_PIXEL_SIZE)
        font.setWeight(QFont.Weight.DemiBold)

    return font


def node_fill(colours: Colours, node: GraphNode) -> QColor:
    colour = kind_colour(colours, node.kind)

    if node.closed:
        colour.setAlphaF(CLOSED_FILL_OPACITY)

    return colour


def node_border(colours: Colours, node: GraphNode) -> QPen:
    if node.closed:
        pen = QPen(kind_colour(colours, node.kind), BORDER_WIDTH)
    elif node.partial:
        pen = QPen(QColor(colours.faint_text), BORDER_WIDTH)
    else:
        return QPen(QColor(colours.surface), BORDER_WIDTH)
    pen.setDashPattern(list(DASH_PATTERN))

    return pen


def label_colour(colours: Colours, kind: EntityKind) -> QColor:
    return QColor(colours.muted_text if kind is EntityKind.ESTABLISHMENT else colours.text)


def draw_label_background(painter: QPainter, area: QRectF, colours: Colours) -> None:
    background = QColor(colours.graph_background)
    background.setAlphaF(LABEL_BACKGROUND_OPACITY)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(background)
    padded = area.adjusted(-LABEL_PADDING, -LABEL_PADDING, LABEL_PADDING, LABEL_PADDING)
    painter.drawRoundedRect(padded, LABEL_PADDING * 2, LABEL_PADDING * 2)


def edge_colour(colours: Colours, kind: EdgeKind) -> QColor:
    if kind is EdgeKind.DIRECTS:
        return QColor(colours.person)

    if kind is EdgeKind.IDENTITY:
        return QColor(colours.identity)

    return QColor(colours.graph_edge)


def edge_pen(colours: Colours, kind: EdgeKind) -> QPen:
    pen = QPen(edge_colour(colours, kind), EDGE_WIDTHS[kind])
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)

    if kind is EdgeKind.IDENTITY:
        pen.setDashPattern(list(IDENTITY_DASH_PATTERN))

    return pen


def edge_label_font(kind: EdgeKind) -> QFont:
    font = QFont(list(FONT_FAMILIES))
    font.setPixelSize(EDGE_LABEL_PIXEL_SIZE)
    font.setWeight(QFont.Weight.DemiBold if kind is EdgeKind.IDENTITY else QFont.Weight.Normal)

    return font


def edge_label_colour(colours: Colours, kind: EdgeKind) -> QColor:
    return QColor(colours.identity if kind is EdgeKind.IDENTITY else colours.muted_text)


def boundary_point(path: QPainterPath, centre: QPointF, towards: QPointF) -> QPointF:
    inside = 0.0
    outside = 1.0

    for _ in range(BOUNDARY_STEPS):
        middle = (inside + outside) / 2

        if path.contains((towards - centre) * middle):
            inside = middle
        else:
            outside = middle

    return centre + (towards - centre) * outside


def upright_angle(start: QPointF, end: QPointF) -> float:
    angle = math.degrees(math.atan2(end.y() - start.y(), end.x() - start.x()))

    if angle > RIGHT_ANGLE:
        return angle - HALF_TURN

    if angle <= -RIGHT_ANGLE:
        return angle + HALF_TURN

    return angle


def arrow_head(tip: QPointF, start: QPointF) -> QPolygonF:
    line = QLineF(tip, start)

    if line.length() == 0:
        return QPolygonF()
    direction = line.unitVector()
    along = QPointF(direction.dx(), direction.dy()) * ARROW_LENGTH
    across = QPointF(-direction.dy(), direction.dx()) * ARROW_HALF_WIDTH
    base = tip + along

    return QPolygonF([tip, base + across, base - across])


def severity_colour(colours: Colours, severity: Severity) -> QColor:
    tokens = {
        Severity.HIGH: colours.high_severity,
        Severity.MEDIUM: colours.medium_severity,
        Severity.LOW: colours.low_severity,
    }

    return QColor(tokens[severity])


def ring_path(node: GraphNode, order: int = 0) -> QPainterPath:
    reach = BORDER_WIDTH / 2 + RING_OFFSET + RING_WIDTH / 2 + order * (RING_WIDTH + RING_GAP)

    return shape_path(node.shape, node.size + reach * 2)


def ring_paths(node: GraphNode) -> list[QPainterPath]:
    if node.severity is None:
        return []

    return [ring_path(node, order) for order in range(RING_COUNTS[node.severity])]


def ring_pen(colours: Colours, severity: Severity) -> QPen:
    pen = QPen(severity_colour(colours, severity), RING_WIDTH)

    if severity is Severity.LOW:
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        pen.setDashPattern(list(LOW_RING_DASH_PATTERN))

    return pen


def note_marker_area(node: GraphNode) -> QRectF:
    return QRectF(
        node.size / 2 - NOTE_MARKER_WIDTH / 2,
        -node.size / 2 - NOTE_MARKER_HEIGHT / 2,
        NOTE_MARKER_WIDTH,
        NOTE_MARKER_HEIGHT,
    )


def note_marker_path(node: GraphNode) -> QPainterPath:
    return note_page_path(note_marker_area(node))


def note_page_path(area: QRectF) -> QPainterPath:
    path = QPainterPath()
    path.moveTo(area.left(), area.top())
    path.lineTo(area.right() - NOTE_MARKER_FOLD, area.top())
    path.lineTo(area.right(), area.top() + NOTE_MARKER_FOLD)
    path.lineTo(area.right(), area.bottom())
    path.lineTo(area.left(), area.bottom())
    path.closeSubpath()

    for line in (0.45, 0.7):
        y = area.top() + area.height() * line
        path.moveTo(area.left() + 2, y)
        path.lineTo(area.right() - 2, y)

    return path


def draw_note_page(painter: QPainter, path: QPainterPath, colours: Colours) -> None:
    painter.setPen(QPen(QColor(colours.text), NOTE_MARKER_PEN_WIDTH))
    painter.setBrush(QColor(colours.raised_surface))
    painter.drawPath(path)


def verdict_badge_area(node: GraphNode) -> QRectF:
    radius = VERDICT_BADGE_RADIUS

    return QRectF(-node.size / 2 - radius, -node.size / 2 - radius, radius * 2, radius * 2)


def verdict_font() -> QFont:
    font = QFont(list(FONT_FAMILIES))
    font.setPointSizeF(VERDICT_FONT_SIZE)
    font.setWeight(QFont.Weight.Bold)

    return font


def draw_verdict_badge(
    painter: QPainter, area: QRectF, verdict: Verdict, colours: Colours
) -> None:
    painter.setPen(QPen(QColor(colours.text), NOTE_MARKER_PEN_WIDTH))
    painter.setBrush(QColor(colours.raised_surface))
    painter.drawEllipse(area)
    painter.setFont(verdict_font())
    painter.drawText(area, Qt.AlignmentFlag.AlignCenter, VERDICT_GLYPHS[verdict])


def selection_area(node: GraphNode) -> QRectF:
    half_size = node.size / 2 + SELECTION_PADDING

    return QRectF(-half_size, -half_size, half_size * 2, half_size * 2)


def selection_colour(colours: Colours) -> QColor:
    colour = QColor(colours.accent)
    colour.setAlphaF(SELECTION_OPACITY)

    return colour


class GraphScene(QGraphicsScene):
    def __init__(self, colours_provider: ColoursProvider, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.colours_provider = colours_provider
        self.setItemIndexMethod(QGraphicsScene.ItemIndexMethod.NoIndex)
        self.node_items: dict[str, NodeItem] = {}
        self.edge_items: list[EdgeItem] = []

    def colours(self) -> Colours:
        return self.colours_provider()

    def show_drawing(self, drawing: GraphDrawing) -> None:
        self.clear()
        self.node_items = {}

        for node in drawing.nodes:
            item = NodeItem(node)
            item.setToolTip(entity_summary(drawing, node))
            self.addItem(item)
            self.node_items[node.identifier] = item
        self.edge_items = []

        for edge in drawing.edges:
            source = self.node_items[edge.source]
            target = self.node_items[edge.target]
            edge_item = EdgeItem(edge, source, target)
            self.addItem(edge_item)
            self.edge_items.append(edge_item)

    def selected_identifier(self) -> str | None:
        selected = [item for item in self.selectedItems() if isinstance(item, NodeItem)]

        return selected[0].node.identifier if selected else None

    def select(self, identifier: str | None) -> bool:
        item = self.node_items.get(identifier or "")
        was_blocked = self.blockSignals(True)
        self.clearSelection()

        if item is not None:
            item.setSelected(True)
        self.blockSignals(was_blocked)

        if not was_blocked:
            self.selectionChanged.emit()

        return item is not None


class NodeItem(QGraphicsItem):
    def __init__(self, node: GraphNode) -> None:
        super().__init__()
        self.node = node
        self.edge_items: list[EdgeItem] = []
        self.setPos(node.x, node.y)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.font = label_font(node.kind)
        self.path = shape_path(node.shape, node.size)
        text_area = QFontMetricsF(self.font).boundingRect(
            QRectF(), Qt.AlignmentFlag.AlignHCenter, node.label
        )
        text_area.moveCenter(QPointF(0, 0))
        text_area.moveTop(node.size / 2 + LABEL_MARGIN)
        self.label_area = text_area

    def colours(self) -> Colours:
        scene = self.scene()
        assert isinstance(scene, GraphScene)

        return scene.colours()

    @override
    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value: object) -> object:
        if change is QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            for edge_item in self.edge_items:
                edge_item.follow_ends()

        return super().itemChange(change, value)

    @property
    def point(self) -> tuple[float, float]:
        return (self.pos().x(), self.pos().y())

    @override
    def boundingRect(self) -> QRectF:
        half_size = self.node.size / 2 + SELECTION_PADDING
        shape_area = QRectF(-half_size, -half_size, half_size * 2, half_size * 2)
        label_area = self.label_area.adjusted(
            -LABEL_PADDING, -LABEL_PADDING, LABEL_PADDING, LABEL_PADDING
        )
        marker_area = note_marker_area(self.node).adjusted(-1, -1, 1, 1)
        badge_area = verdict_badge_area(self.node).adjusted(-1, -1, 1, 1)

        return shape_area.united(label_area).united(marker_area).united(badge_area)

    @override
    def shape(self) -> QPainterPath:
        return self.path

    @override
    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        colours = self.colours()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        if self.isSelected():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(selection_colour(colours))
            area = selection_area(self.node)
            painter.drawRoundedRect(area, area.width() / 8, area.width() / 8)

        if self.node.severity is not None:
            painter.setPen(ring_pen(colours, self.node.severity))
            painter.setBrush(Qt.BrushStyle.NoBrush)

            for path in ring_paths(self.node):
                painter.drawPath(path)
        painter.setPen(node_border(colours, self.node))
        painter.setBrush(node_fill(colours, self.node))
        painter.drawPath(self.path)

        if self.node.noted:
            draw_note_page(painter, note_marker_path(self.node), colours)

        if self.node.verdict is not None:
            draw_verdict_badge(painter, verdict_badge_area(self.node), self.node.verdict, colours)
        draw_label_background(painter, self.label_area, colours)
        painter.setFont(self.font)
        painter.setPen(label_colour(colours, self.node.kind))
        painter.drawText(self.label_area, Qt.AlignmentFlag.AlignHCenter, self.node.label)


class EdgeItem(QGraphicsItem):
    def __init__(self, edge: GraphEdge, source: "NodeItem", target: "NodeItem") -> None:
        super().__init__()
        self.edge = edge
        self.source = source
        self.target = target
        self.setZValue(-1)
        self.font = edge_label_font(edge.kind)
        self.label_area = QFontMetricsF(self.font).boundingRect(edge.label)
        self.label_area.moveCenter(QPointF(0, 0))
        self.start = QPointF()
        self.end = QPointF()
        self.arrow = QPolygonF()
        self.line_end = QPointF()
        self.label_angle = 0.0
        self.follow_ends()
        source.edge_items.append(self)
        target.edge_items.append(self)

    def follow_ends(self) -> None:
        self.prepareGeometryChange()
        source_centre = self.source.pos()
        target_centre = self.target.pos()
        self.start = boundary_point(self.source.path, source_centre, target_centre)
        self.end = boundary_point(self.target.path, target_centre, source_centre)
        self.arrow = arrow_head(self.end, self.start) if self.edge.has_arrow else QPolygonF()
        self.line_end = (
            self.end if self.arrow.isEmpty() else (self.arrow.at(1) + self.arrow.at(2)) / 2
        )
        self.label_angle = upright_angle(self.start, self.end)

    @property
    def middle(self) -> QPointF:
        return (self.start + self.end) / 2

    def colours(self) -> Colours:
        scene = self.scene()
        assert isinstance(scene, GraphScene)

        return scene.colours()

    @override
    def boundingRect(self) -> QRectF:
        line_area = QRectF(self.start, self.end).normalized()
        line_area = line_area.united(self.arrow.boundingRect())
        reach = max(self.label_area.width(), self.label_area.height()) / 2 + LABEL_PADDING
        label_area = QRectF(
            self.middle - QPointF(reach, reach), self.middle + QPointF(reach, reach)
        )

        if self.edge.label:
            line_area = line_area.united(label_area)

        return line_area.adjusted(-EDGE_MARGIN, -EDGE_MARGIN, EDGE_MARGIN, EDGE_MARGIN)

    @override
    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        colours = self.colours()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(edge_pen(colours, self.edge.kind))
        painter.drawLine(QLineF(self.start, self.line_end))

        if self.edge.has_arrow:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(edge_colour(colours, self.edge.kind))
            painter.drawPolygon(self.arrow)

        if not self.edge.label:
            return
        painter.save()
        painter.translate(self.middle)
        painter.rotate(self.label_angle)
        draw_label_background(painter, self.label_area, colours)
        painter.setFont(self.font)
        painter.setPen(edge_label_colour(colours, self.edge.kind))
        painter.drawText(self.label_area, Qt.AlignmentFlag.AlignCenter, self.edge.label)
        painter.restore()


class GraphView(QGraphicsView):
    selection_changed = Signal(str)
    entities_moved = Signal(dict)

    def __init__(self, colours_provider: ColoursProvider, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("graphView")
        self.setAccessibleName(GRAPH_ACCESSIBLE_NAME)
        self.graph_scene = GraphScene(colours_provider, self)
        self.setScene(self.graph_scene)
        self.drawing = GraphDrawing()
        self.selected_identifier: str | None = None
        self.points_before_drag: dict[str, tuple[float, float]] = {}
        self.graph_scene.selectionChanged.connect(self.follow_selection)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
        )
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.graph_filter = GraphFilter()
        self.follows_fit = True

    def show_drawing(self, drawing: GraphDrawing) -> None:
        kept = self.selected_identifier
        first_drawing = not self.drawing.nodes
        self.drawing = drawing
        self.graph_scene.blockSignals(True)
        self.graph_scene.show_drawing(drawing)
        self.graph_scene.select(kept)
        self.apply_filter_to_items()
        self.graph_scene.blockSignals(False)
        self.follow_selection()
        self.describe()

        if first_drawing or self.follows_fit or not drawing.nodes:
            self.fit()
        else:
            self.widen_scene()

    def apply_filter(self, graph_filter: GraphFilter) -> None:
        self.graph_filter = graph_filter
        self.apply_filter_to_items()
        self.follow_selection()
        self.describe()

    def apply_filter_to_items(self) -> None:
        for item in self.graph_scene.node_items.values():
            shown = self.graph_filter.shows(item.node)
            item.setVisible(shown)

            if not shown:
                item.setSelected(False)

        for edge_item in self.graph_scene.edge_items:
            edge_item.setVisible(edge_item.source.isVisible() and edge_item.target.isVisible())

    def shown_identifiers(self) -> set[str]:
        return self.graph_filter.shown_identifiers(self.drawing)

    def select(self, identifier: str) -> bool:
        found = self.graph_scene.select(identifier)

        if found:
            self.ensureVisible(self.graph_scene.node_items[identifier], 0, 0)

        return found

    def follow_selection(self) -> None:
        identifier = self.graph_scene.selected_identifier()

        if identifier == self.selected_identifier:
            return
        self.selected_identifier = identifier
        self.describe()

        if identifier is not None and self.isVisible():
            summary = entity_summary(self.drawing, self.drawing.require_node(identifier))
            announcements.announce(self, summary, announcements.POLITE)
        self.selection_changed.emit(identifier or "")

    def describe(self) -> None:
        if self.selected_identifier is None:
            self.setAccessibleDescription(graph_description(self.drawing, self.graph_filter))
        else:
            self.setAccessibleDescription(
                entity_description(self.drawing, self.selected_identifier)
            )

    def fit(self) -> None:
        self.follows_fit = True
        self.resetTransform()

        if not self.drawing.nodes:
            self.setSceneRect(QRectF())

            return
        area = self.graph_scene.itemsBoundingRect().adjusted(
            -FIT_PADDING, -FIT_PADDING, FIT_PADDING, FIT_PADDING
        )
        self.widen_scene()
        viewport = self.viewport().rect()
        scale = min(
            viewport.width() / area.width(), viewport.height() / area.height(), MAXIMUM_FIT_SCALE
        )
        self.scale(scale, scale)
        self.centerOn(area.center())

    def widen_scene(self) -> None:
        area = self.graph_scene.itemsBoundingRect()
        margin = PANNING_MARGIN + max(area.width(), area.height())
        self.setSceneRect(area.adjusted(-margin, -margin, margin, margin))

    @property
    def zoom(self) -> float:
        return self.transform().m11()

    def zoom_by(self, factor: float) -> None:
        target = min(max(self.zoom * factor, MINIMUM_SCALE), MAXIMUM_SCALE)

        if target == self.zoom:
            return
        self.follows_fit = False
        self.scale(target / self.zoom, target / self.zoom)

    def zoom_in(self) -> None:
        self.zoom_by(ZOOM_STEP)

    def zoom_out(self) -> None:
        self.zoom_by(1 / ZOOM_STEP)

    def pan(self, direction: Direction) -> None:
        self.follows_fit = False
        step_x, step_y = direction.value
        horizontal = self.horizontalScrollBar()
        vertical = self.verticalScrollBar()
        horizontal.setValue(horizontal.value() + int(step_x * PAN_STEP))
        vertical.setValue(vertical.value() + int(step_y * PAN_STEP))

    def navigate(self, direction: Direction) -> None:
        points = self.current_points()
        shown = self.shown_identifiers()

        if self.selected_identifier is None:
            target = starting_entity(self.drawing, points, shown)
        else:
            target = linked_towards(
                self.drawing, points, self.selected_identifier, direction, shown
            )

        if target is None:
            announcements.announce(self, NO_LINK_TOWARDS_TEXT, announcements.POLITE)

            return
        self.select(target)

    def move_selection(self, direction: Direction) -> None:
        if self.selected_identifier is None:
            return
        item = self.graph_scene.node_items[self.selected_identifier]
        step_x, step_y = direction.value
        item.moveBy(step_x * MOVE_STEP, step_y * MOVE_STEP)
        self.ensureVisible(item, 0, 0)
        self.entities_moved.emit({self.selected_identifier: item.point})

    @override
    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = Qt.Key(event.key())
        modifiers = event.modifiers()
        direction = ARROW_DIRECTIONS.get(key)

        if direction is not None and modifiers & Qt.KeyboardModifier.ShiftModifier:
            self.pan(direction)
        elif direction is not None and modifiers & Qt.KeyboardModifier.AltModifier:
            self.move_selection(direction)
        elif direction is not None:
            self.navigate(direction)
        elif key in ZOOM_IN_KEYS:
            self.zoom_in()
        elif key in ZOOM_OUT_KEYS:
            self.zoom_out()
        elif key in FIT_KEYS:
            self.fit()
        elif key == Qt.Key.Key_Escape and self.selected_identifier is not None:
            self.graph_scene.select(None)
        else:
            super().keyPressEvent(event)

    @override
    def wheelEvent(self, event: QWheelEvent) -> None:
        steps = event.angleDelta().y() / 120

        if not steps:
            return
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.zoom_by(ZOOM_STEP**steps)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        event.accept()

    def current_points(self) -> dict[str, tuple[float, float]]:
        return {identifier: item.point for identifier, item in self.graph_scene.node_items.items()}

    @override
    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.points_before_drag = self.current_points()
        super().mousePressEvent(event)

    @override
    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton:
            self.follows_fit = False
        super().mouseMoveEvent(event)

    @override
    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        super().mouseReleaseEvent(event)
        moved = {
            identifier: point
            for identifier, point in self.current_points().items()
            if self.points_before_drag.get(identifier, point) != point
        }
        self.points_before_drag = {}

        if moved:
            self.entities_moved.emit(moved)

    @override
    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)

        if self.follows_fit:
            self.fit()

    @override
    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)

        if event.type() in {QEvent.Type.StyleChange, QEvent.Type.PaletteChange}:
            self.viewport().update()

    @override
    def drawBackground(self, painter: QPainter, rect: QRectF | QRect) -> None:
        colours = self.graph_scene.colours()
        painter.fillRect(QRectF(rect), QColor(colours.graph_background))
        painter.save()
        painter.resetTransform()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colours.graph_grid))
        area = self.viewport().rect()
        row = GRID_STEP / 2

        while row < area.height():
            column = GRID_STEP / 2

            while column < area.width():
                painter.drawEllipse(QPointF(column, row), GRID_DOT_RADIUS, GRID_DOT_RADIUS)
                column += GRID_STEP
            row += GRID_STEP
        painter.restore()
