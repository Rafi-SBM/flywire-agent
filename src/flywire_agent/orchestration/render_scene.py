"""Workflow step that builds the Neuroglancer scene."""

from __future__ import annotations

from typing import Any

from flywire_agent.schemas.common import CoordinateMetadata, SnapshotContext
from flywire_agent.schemas.results import ConnectivityResult, QCReport, ResolutionReport
from flywire_agent.visualization.scene import build_neuroglancer_scene


def render_scene(
    *,
    context: SnapshotContext,
    coordinate_metadata: CoordinateMetadata,
    resolution: ResolutionReport,
    graph: ConnectivityResult,
    qc: QCReport,
    neuron_positions: dict[int, tuple[float, float, float]] | None = None,
) -> dict[str, Any]:
    """Generate coordinate-validated Neuroglancer viewer state JSON."""
    return build_neuroglancer_scene(
        context=context,
        coordinate_metadata=coordinate_metadata,
        resolution=resolution,
        graph=graph,
        qc=qc,
        neuron_positions=neuron_positions,
    )
