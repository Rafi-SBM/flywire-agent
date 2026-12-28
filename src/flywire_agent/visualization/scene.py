"""Coordinate-validated Neuroglancer state JSON and URL builder (scene export)."""

from __future__ import annotations

import json
import urllib.parse
from typing import Any

from flywire_agent.schemas.common import CoordinateMetadata, DatasetMode, QCStatus, SnapshotContext
from flywire_agent.schemas.results import ConnectivityResult, QCReport, ResolutionReport

FAFB_VOXEL_TO_NM = (4.0, 4.0, 40.0)
FAFB_VOXEL_TO_UM = (0.004, 0.004, 0.040)


def convert_fafb_voxel_to_um(x: float, y: float, z: float) -> tuple[float, float, float]:
    """Convert FAFB14.1 4x4x40 nm voxel coordinates to micrometres."""
    return (x * FAFB_VOXEL_TO_UM[0], y * FAFB_VOXEL_TO_UM[1], z * FAFB_VOXEL_TO_UM[2])


def build_neuroglancer_scene(
    *,
    context: SnapshotContext,
    coordinate_metadata: CoordinateMetadata,
    resolution: ResolutionReport,
    graph: ConnectivityResult,
    qc: QCReport,
    neuron_positions: dict[int, tuple[float, float, float]] | None = None,
) -> dict[str, Any]:
    """Build coordinate-validated Neuroglancer state JSON with lossless string segment IDs."""
    seed_set = set(graph.seed_root_ids)
    upstream_ids: set[int] = set()
    downstream_ids: set[int] = set()
    for edge in graph.edges:
        if edge.pre_root_id in seed_set and edge.post_root_id not in seed_set:
            downstream_ids.add(edge.post_root_id)
        if edge.post_root_id in seed_set and edge.pre_root_id not in seed_set:
            upstream_ids.add(edge.pre_root_id)

    qc_anomaly_ids = {
        q.root_id
        for q in qc.results
        if q.qc_status
        in (
            QCStatus.VERIFIED_SEGMENTATION_ISSUE,
            QCStatus.SUSPECTED_MORPHOLOGICAL_ANOMALY,
            QCStatus.HUMAN_REVIEW_REQUIRED,
        )
    }

    # Historical snapshot fidelity disclosure
    is_historical_live = (
        context.mode == DatasetMode.HISTORICAL_SNAPSHOT
        and context.materialization_version is not None
        and context.materialization_version != 783
    )
    historical_faithful = not is_historical_live
    limitation_note = (
        None
        if historical_faithful
        else (
            f"Historical snapshot v{context.materialization_version} cannot be faithfully "
            "reconstructed by a live ChunkedGraph viewer layer without a timestamp-pinned segmentation source."
        )
    )

    dims = (
        {"x": [4e-9, "m"], "y": [4e-9, "m"], "z": [4e-8, "m"]}
        if coordinate_metadata.voxel_size_nm == (4.0, 4.0, 40.0)
        else {"x": [1e-6, "m"], "y": [1e-6, "m"], "z": [1e-6, "m"]}
    )

    # Deterministic camera position from available coordinates
    cam_pos = (
        [120000.0, 50000.0, 3500.0]
        if coordinate_metadata.voxel_size_nm == (4.0, 4.0, 40.0)
        else [480.0, 200.0, 140.0]
    )
    if neuron_positions:
        valid_pts = [neuron_positions[nid] for nid in sorted(seed_set) if nid in neuron_positions]
        if not valid_pts:
            valid_pts = [neuron_positions[k] for k in sorted(neuron_positions)]
        if valid_pts:
            cam_pos = [
                round(sum(p[0] for p in valid_pts) / len(valid_pts), 2),
                round(sum(p[1] for p in valid_pts) / len(valid_pts), 2),
                round(sum(p[2] for p in valid_pts) / len(valid_pts), 2),
            ]

    if context.mode == DatasetMode.SYNTHETIC_FIXTURE:
        seg_source = f"synthetic://flywire_fixture_v{context.materialization_version or 'latest'}"
        em_source = "synthetic://fafb_v14_fixture"
    else:
        seg_source = (
            "precomputed://gs://flywire_v141_m783"
            if context.materialization_version == 783
            else f"graphene://https://prodv1.flywire-daf.com/segmentation/table/{context.datastack}"
        )
        em_source = "precomputed://https://bossdb-open-data.s3.amazonaws.com/flywire/fafbv14"

    layers: list[dict[str, Any]] = [
        {
            "type": "image",
            "name": "fafb_v14_em",
            "source": em_source,
        },
        {
            "type": "segmentation",
            "name": f"seed_neurons_v{context.materialization_version or 'live'}",
            "source": seg_source,
            "segments": [str(rid) for rid in sorted(seed_set)],
            "segmentColors": {str(rid): "#00e5ff" for rid in sorted(seed_set)},
        },
    ]

    if upstream_ids:
        layers.append(
            {
                "type": "segmentation",
                "name": "upstream_partners",
                "source": seg_source,
                "segments": [str(rid) for rid in sorted(upstream_ids)],
                "segmentColors": {str(rid): "#4caf50" for rid in sorted(upstream_ids)},
            }
        )
    if downstream_ids:
        layers.append(
            {
                "type": "segmentation",
                "name": "downstream_partners",
                "source": seg_source,
                "segments": [str(rid) for rid in sorted(downstream_ids)],
                "segmentColors": {str(rid): "#ff9800" for rid in sorted(downstream_ids)},
            }
        )
    if qc_anomaly_ids:
        layers.append(
            {
                "type": "segmentation",
                "name": "qc_anomalies",
                "source": seg_source,
                "segments": [str(rid) for rid in sorted(qc_anomaly_ids)],
                "segmentColors": {str(rid): "#f44336" for rid in sorted(qc_anomaly_ids)},
            }
        )
    if graph.raw_synapses:
        layers.append(
            {
                "type": "annotation",
                "name": "chemical_synapses",
                "annotations": [
                    {
                        "id": syn.synapse_id,
                        "type": "point",
                        "point": [syn.x, syn.y, syn.z],
                        "description": f"{syn.pre_root_id}->{syn.post_root_id} ({syn.predicted_nt or 'unknown'})",
                    }
                    for syn in graph.raw_synapses[:500]
                ],
            }
        )

    return {
        "dimensions": dims,
        "position": cam_pos,
        "crossSectionScale": 2.0,
        "projectionScale": 100000.0,
        "layers": layers,
        "layout": "xy-3d",
        "flywire_agent_metadata": {
            "dataset": context.dataset.value,
            "mode": context.mode.value,
            "materialization_version": context.materialization_version,
            "coordinate_space": coordinate_metadata.space.value,
            "coordinate_units": coordinate_metadata.units,
            "historical_reconstruction_faithful": historical_faithful,
            "limitation_note": limitation_note,
            "is_synthetic_fixture": context.mode == DatasetMode.SYNTHETIC_FIXTURE,
        },
    }


def encode_neuroglancer_url(
    scene: dict[str, Any],
    base_url: str = "https://neuroglancer-demo.appspot.com/#!",
) -> str:
    """Encode viewer-state JSON into a shareable Neuroglancer fragment URL."""
    payload = {k: v for k, v in scene.items() if k != "flywire_agent_metadata"}
    encoded = urllib.parse.quote(json.dumps(payload, separators=(",", ":")), safe="")
    return f"{base_url}{encoded}"
