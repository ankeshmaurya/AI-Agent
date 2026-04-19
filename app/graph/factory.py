from __future__ import annotations

from app.graph.nodes import GraphDependencies
from app.graph.workflow import build_support_graph


def create_graph_app(dependencies: GraphDependencies):
    """Factory entrypoint used by API layer to initialize the compiled graph once."""
    return build_support_graph(dependencies)
