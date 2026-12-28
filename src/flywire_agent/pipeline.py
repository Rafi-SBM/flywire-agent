"""End-to-end deterministic execution pipeline tying all scientific engines together."""

from __future__ import annotations

import json
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from flywire_agent.connectivity.tracer import Tracer
from flywire_agent.datasets.base import ConnectomeAdapter, create_adapter
from flywire_agent.datasets.errors import SnapshotUnavailableError
from flywire_agent.morphology.qc import MorphologyQC
from flywire_agent.provenance.manifest import (
    build_manifest,
    dataset_file_hashes,
    render_markdown_report,
    verify_artifact_bundle,
    write_artifact_bundle,
)
from flywire_agent.resolution.resolver import Resolver
from flywire_agent.schemas.common import DatasetMode, ExecutionStatus, SnapshotContext
from flywire_agent.schemas.plan import EntityQuerySpec, ExecutionPlan
from flywire_agent.schemas.results import (
    CompletenessMetadata,
    ConnectivityResult,
    PipelineRunBundle,
)
from flywire_agent.verification.verifier import IndependentVerifier
from flywire_agent.visualization.scene import build_neuroglancer_scene


def run_pipeline(
    plan: ExecutionPlan,
    *,
    adapter: ConnectomeAdapter | None = None,
    static_dir: Path | str | None = None,
    cache_dir: Path | str | None = None,
    out_dir: Path | str | None = None,
    run_id: str | None = None,
) -> PipelineRunBundle:
    """Execute a typed ExecutionPlan deterministically without any LLM involvement."""
    t0 = time.perf_counter()
    active_snapshot = plan.target_snapshot or plan.snapshot
    actual_run_id = run_id or f"run_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"

    active_adapter = adapter or create_adapter(
        active_snapshot,
        static_dir=static_dir,
        cache_dir=cache_dir,
    )
    coord_meta = active_adapter.get_coordinate_metadata()

    # Version-aware entity resolution
    effective_entities = plan.entities
    if (
        plan.target_snapshot is not None
        and effective_entities.source_materialization is None
        and plan.snapshot.materialization_version is not None
    ):
        effective_entities = effective_entities.model_copy(
            update={"source_materialization": plan.snapshot.materialization_version}
        )
    resolver = Resolver(active_adapter)
    resolution = resolver.resolve(effective_entities, active_snapshot, plan.resolution_policy)
    seed_ids = sorted(
        {e.resolved_root_id for e in resolution.entities if e.resolved_root_id is not None}
    )

    # Deterministic circuit traversal (only on cleanly resolved seeds)
    tracer = Tracer(active_adapter)
    if resolution.has_ambiguities and not seed_ids:
        graph = ConnectivityResult(
            seed_root_ids=[],
            node_ids=[],
            edges=[],
            completeness=CompletenessMetadata(
                total_candidate_edges=0,
                returned_edges=0,
                pagination_complete=True,
                empty_result_reason="quarantined_ambiguous_entities_fail_closed",
            ),
            warnings=["Traversal halted because all candidate entities were quarantined as ambiguous."],
        )
    else:
        graph = tracer.trace(seed_ids, plan.traversal, active_snapshot)

    # Stratified morphological QC across participating nodes
    node_records: list[dict[str, Any]] = []
    if graph.node_ids:
        try:
            node_records = active_adapter.query_annotations(
                EntityQuerySpec(root_ids=graph.node_ids), active_snapshot
            )
        except SnapshotUnavailableError:
            node_records = []
    known_rids = {int(n["root_id"]) for n in node_records}
    for nid in graph.node_ids:
        if nid not in known_rids:
            node_records.append({"root_id": nid})

    qc_engine = MorphologyQC(active_adapter)
    qc = qc_engine.assess_neurons(node_records, plan.qc, active_snapshot)

    # Coordinate-validated Neuroglancer scene
    neuron_positions: dict[int, tuple[float, float, float]] = {}
    for nr in node_records:
        if nr.get("pos_x") is not None and nr.get("pos_y") is not None and nr.get("pos_z") is not None:
            neuron_positions[int(nr["root_id"])] = (
                float(nr["pos_x"]),
                float(nr["pos_y"]),
                float(nr["pos_z"]),
            )
    scene: dict[str, Any] = {}
    if plan.render_scene:
        scene = build_neuroglancer_scene(
            context=active_snapshot,
            coordinate_metadata=coord_meta,
            resolution=resolution,
            graph=graph,
            qc=qc,
            neuron_positions=neuron_positions,
        )

    duration = time.perf_counter() - t0
    warnings = list(resolution.warnings) + list(graph.warnings) + list(qc.warnings)
    replay_needs_archive = any(
        e.status.value == "snapshot_unavailable" for e in resolution.entities
    )

    prelim_manifest = build_manifest(
        run_id=actual_run_id,
        plan=plan,
        resolution=resolution,
        graph=graph,
        coordinate_metadata=coord_meta,
        api_request_metadata=active_adapter.get_request_log(),
        duration_sec=duration,
        verification_status=ExecutionStatus.FAILED,
        warnings=warnings,
        errors=[],
        replay_requires_local_archive=replay_needs_archive,
    )

    prelim_manifest = prelim_manifest.model_copy(
        update={"table_versions": dataset_file_hashes(static_dir or active_snapshot.archive_path)}
    )

    verifier = IndependentVerifier()
    verification = verifier.verify(
        plan=plan,
        resolution=resolution,
        graph=graph,
        qc=qc,
        manifest=prelim_manifest,
        scene=scene if plan.render_scene else None,
    )

    final_manifest = prelim_manifest.model_copy(
        update={
            "verification_status": verification.overall_status,
            "warnings": sorted(set(warnings + verification.warnings)),
            "errors": list(verification.errors),
        }
    )

    report_md = render_markdown_report(
        plan=plan,
        resolution=resolution,
        graph=graph,
        qc=qc,
        verification=verification,
        manifest=final_manifest,
    )

    bundle = PipelineRunBundle(
        plan=plan,
        resolution=resolution,
        graph=graph,
        qc=qc,
        verification=verification,
        manifest=final_manifest,
        scene=scene,
        report_markdown=report_md,
    )

    if out_dir is not None:
        persisted_manifest = write_artifact_bundle(bundle, out_dir)
        bundle = bundle.model_copy(update={"manifest": persisted_manifest})

    return bundle


def replay_bundle(
    bundle_dir: Path | str,
    *,
    static_dir: Path | str | None = None,
    out_dir: Path | str | None = None,
    allow_migration_to_version: int | None = None,
) -> tuple[PipelineRunBundle, dict[str, Any]]:
    """Replay a recorded ExecutionPlan deterministically and compare against original outputs."""
    src = Path(bundle_dir)
    ok, issues = verify_artifact_bundle(src)
    if not ok:
        raise ValueError(f"Source bundle failed integrity verification: {issues}")

    plan = ExecutionPlan.model_validate(json.loads((src / "plan.json").read_text(encoding="utf-8")))
    orig_manifest = json.loads((src / "manifest.json").read_text(encoding="utf-8"))

    if allow_migration_to_version is not None:
        new_target = SnapshotContext(
            dataset=plan.snapshot.dataset,
            datastack=plan.snapshot.datastack,
            mode=plan.snapshot.mode,
            materialization_version=allow_migration_to_version,
            is_replay=False,
            is_migration=True,
            archive_path=plan.snapshot.archive_path,
        )
        replay_plan = plan.model_copy(
            update={
                "target_snapshot": new_target,
                "entities": plan.entities.model_copy(
                    update={
                        "source_materialization": plan.entities.source_materialization
                        or plan.snapshot.materialization_version
                    }
                ),
            }
        )
    else:
        replay_snap = plan.snapshot.model_copy(update={"is_replay": True})
        replay_plan = plan.model_copy(update={"snapshot": replay_snap})

    replayed = run_pipeline(replay_plan, static_dir=static_dir, out_dir=out_dir)

    import pyarrow.parquet as pq

    edges_tbl = pq.read_table(src / "edges.parquet").to_pylist()
    orig_edges = {
        (str(r["pre_root_id"]), str(r["post_root_id"]), int(r["hop"])): int(r["synapse_count"])
        for r in edges_tbl
    }
    new_edges = {
        (str(e.pre_root_id), str(e.post_root_id), int(e.hop)): int(e.synapse_count)
        for e in replayed.graph.edges
    }

    diff_summary = {
        "source_run_id": orig_manifest["run_id"],
        "replay_run_id": replayed.manifest.run_id,
        "is_migration": replayed.manifest.is_migration,
        "exact_edge_match": orig_edges == new_edges,
        "original_edge_count": len(orig_edges),
        "replayed_edge_count": len(new_edges),
        "verification_status": replayed.verification.overall_status.value,
    }
    return replayed, diff_summary


def mode_from_string(mode_str: str) -> DatasetMode:
    return DatasetMode(mode_str)
