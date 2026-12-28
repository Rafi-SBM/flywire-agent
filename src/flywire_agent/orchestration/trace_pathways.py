"""Workflow step that runs the tracer."""

from __future__ import annotations

from flywire_agent.connectivity.tracer import Tracer
from flywire_agent.datasets.base import ConnectomeAdapter
from flywire_agent.schemas.common import SnapshotContext
from flywire_agent.schemas.plan import TraversalSpec
from flywire_agent.schemas.results import ConnectivityResult


def trace_pathways(
    adapter: ConnectomeAdapter,
    seed_root_ids: list[int],
    traversal: TraversalSpec,
    context: SnapshotContext,
) -> ConnectivityResult:
    """Run deterministic multi-hop connectivity traversal."""
    return Tracer(adapter).trace(seed_root_ids, traversal, context)
