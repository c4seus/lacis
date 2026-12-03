from lacis.graph.drawing import EdgeKind, GraphDrawing, GraphEdge, GraphNode
from lacis.graph.filters import GraphFilter
from lacis.signals.facts import counted
from lacis.storage.entities import EntityKind

LINK_SEPARATOR = "\u00a0; "

CLOSED_WORDS = {EntityKind.COMPANY: "fermée", EntityKind.ESTABLISHMENT: "fermé"}
PARTIAL_WORDS = "connue comme dirigeante seulement"
NOTED_WORDS = "avec une note"
EMPTY_GRAPH_TEXT = "Graphe vide"


def spoken_label(node: GraphNode) -> str:
    if node.kind is EntityKind.PERSON and "\n" in node.label:
        name, _, birth_month = node.label.partition("\n")

        return f"{name} ({birth_month})"

    return node.label.replace("\n", " ")


def edges_of(drawing: GraphDrawing, identifier: str) -> list[GraphEdge]:
    return [edge for edge in drawing.edges if edge.touches(identifier)]


def entity_summary(drawing: GraphDrawing, node: GraphNode) -> str:
    parts = [spoken_label(node), node.kind_label]

    if node.closed:
        parts.append(CLOSED_WORDS[node.kind])

    if node.partial:
        parts.append(PARTIAL_WORDS)
    parts.append(counted(len(edges_of(drawing, node.identifier)), "lien", "liens"))

    if node.severity is not None:
        parts.append(f"signal de sévérité {node.severity.label.lower()}")

    if node.verdict is not None:
        parts.append(f"verdict\u00a0: {node.verdict.label.lower()}")

    if node.noted:
        parts.append(NOTED_WORDS)

    return ", ".join(parts)


def link_description(drawing: GraphDrawing, edge: GraphEdge, identifier: str) -> str:
    other = drawing.require_node(edge.other_end(identifier))
    other_label = spoken_label(other)

    if edge.kind is EdgeKind.IDENTITY:
        return f"{edge.label} que {other_label}"

    if edge.kind is EdgeKind.DIRECTS:
        if edge.source == identifier:
            return f"{edge.label} de {other_label}"

        return f"{edge.label}\u00a0: {other_label}"

    return f"{other.kind_label} {other_label}"


def entity_description(drawing: GraphDrawing, identifier: str) -> str:
    node = drawing.node(identifier)

    if node is None:
        return ""
    links = [link_description(drawing, edge, identifier) for edge in edges_of(drawing, identifier)]
    summary = entity_summary(drawing, node)

    return f"{summary}. Liens\u00a0: {LINK_SEPARATOR.join(links)}." if links else f"{summary}."


def graph_summary(drawing: GraphDrawing) -> str:
    if not drawing.nodes:
        return EMPTY_GRAPH_TEXT
    entities = counted(len(drawing.nodes), "entité", "entités")
    links = counted(len(drawing.edges), "lien", "liens")
    flagged = sum(1 for node in drawing.nodes if node.severity is not None)
    signals = counted(flagged, "entité signalée", "entités signalées")

    return f"{entities}, {links}, {signals}"


def graph_description(drawing: GraphDrawing, graph_filter: GraphFilter) -> str:
    summary = graph_summary(drawing)

    if graph_filter.is_active:
        return f"{summary}, {graph_filter.summary(drawing)}"

    return summary
