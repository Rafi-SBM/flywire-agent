"""Baseline runners for the biological benchmark (real FlyWire v783 evaluation)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from benchmarks.bio_queries import BioBenchmarkTask
from benchmarks.ground_truth.bio_reference import IndependentBioReference

from flywire_agent.connectivity.tracer import Tracer
from flywire_agent.datasets.base import ConnectomeAdapter, create_adapter
from flywire_agent.datasets.errors import FlywireAgentDatasetError
from flywire_agent.orchestration.graph import run_controlled_workflow
from flywire_agent.pipeline import run_pipeline
from flywire_agent.resolution.resolver import Resolver
from flywire_agent.schemas.common import ExecutionStatus


@dataclass
class BioRunOutcome:
    method: str
    task_id: str
    rejected_invalid: bool = False
    false_success: bool = False
    uncaught_exception: bool = False
    reported_status: str = "UNKNOWN"
    resolved_ids: list[int] = field(default_factory=list)
    edges: dict[tuple[int, int, int], int] = field(default_factory=dict)
    top_k_partners: list[int] = field(default_factory=list)
    provenance_complete: bool = False
    plan_hash_sha256: str | None = None
    manifest_run_id: str | None = None
    warnings: list[str] = field(default_factory=list)
    failure_reasons: list[str] = field(default_factory=list)
    negative_disambiguation: str | None = None
    duration_sec: float = 0.0


def run_independent_direct_query(task: BioBenchmarkTask, ref: IndependentBioReference) -> BioRunOutcome:
    t0 = time.perf_counter()
    gt = ref.evaluate_ground_truth(task)
    return BioRunOutcome(
        method="1_independent_direct_static",
        task_id=task.task_id,
        rejected_invalid=bool(gt["invalid_query"]),
        reported_status="INVALID_REJECTED" if gt["invalid_query"] else "OK",
        resolved_ids=list(gt["valid_seeds"]),
        edges=dict(gt["edges"]),
        top_k_partners=list(gt["top_k_partners"]),
        duration_sec=time.perf_counter() - t0,
    )


def run_one_hop_lookup_baseline(
    task: BioBenchmarkTask, *, adapter: ConnectomeAdapter | None = None
) -> BioRunOutcome:
    """One-hop edge lookup with no ID check and no filter check.

    A stand-in written for this benchmark, not a run of fafbseg or any other package. It never
    rejects a bad query because it has no code that could, so its score on the invalid controls
    is by construction. It also ignores multi-hop requests.
    """
    t0 = time.perf_counter()
    plan = task.plan
    active_adapter = adapter or create_adapter(plan.snapshot, static_dir=plan.snapshot.archive_path)
    active_adapter.clear_request_log()
    raw_ids = list(plan.entities.root_ids)
    try:
        rows, _ = active_adapter.query_edges(
            raw_ids,
            direction="both" if plan.traversal.mode in ("common_partners", "shortest_paths") else plan.traversal.mode,
            context=plan.snapshot,
            min_synapses=plan.traversal.min_synapses,
            limit=plan.traversal.top_k,
        )
    except FlywireAgentDatasetError as exc:
        return BioRunOutcome(
            method="2_one_hop_lookup",
            task_id=task.task_id,
            rejected_invalid=True,
            reported_status="ERROR",
            failure_reasons=[str(exc)],
            duration_sec=time.perf_counter() - t0,
        )
    edges: dict[tuple[int, int, int], int] = {}
    for r in rows:
        k = (int(r["pre_root_id"]), int(r["post_root_id"]), 1)
        edges[k] = edges.get(k, 0) + int(r["syn_count"])
    false_success = task.expects_rejection and len(edges) == 0
    return BioRunOutcome(
        method="2_one_hop_lookup",
        task_id=task.task_id,
        rejected_invalid=False,
        false_success=false_success,
        reported_status="OK_UNVERIFIED",
        resolved_ids=raw_ids,
        edges=edges,
        top_k_partners=sorted({k[1] for k in edges} | {k[0] for k in edges}),
        duration_sec=time.perf_counter() - t0,
    )


def run_deterministic_engine_only(
    task: BioBenchmarkTask, *, adapter: ConnectomeAdapter | None = None
) -> BioRunOutcome:
    """Resolver and tracer without the verifier."""
    t0 = time.perf_counter()
    plan = task.plan
    active_adapter = adapter or create_adapter(plan.snapshot, static_dir=plan.snapshot.archive_path)
    active_adapter.clear_request_log()
    try:
        res = Resolver(active_adapter).resolve(plan.entities, plan.snapshot, plan.resolution_policy)
        seeds = sorted({e.resolved_root_id for e in res.entities if e.resolved_root_id is not None})
        graph = Tracer(active_adapter).trace(seeds, plan.traversal, plan.snapshot)
    except FlywireAgentDatasetError as exc:
        return BioRunOutcome(
            method="3_deterministic_core_only",
            task_id=task.task_id,
            rejected_invalid=True,
            reported_status="REJECTED_ADAPTER_ERROR",
            failure_reasons=[str(exc)],
            duration_sec=time.perf_counter() - t0,
        )
    edges = {(e.pre_root_id, e.post_root_id, e.hop): e.synapse_count for e in graph.edges}
    rejected = len(seeds) == 0
    return BioRunOutcome(
        method="3_deterministic_core_only",
        task_id=task.task_id,
        rejected_invalid=rejected,
        reported_status="NO_SEEDS" if rejected else "TRACED",
        resolved_ids=seeds,
        edges=edges,
        top_k_partners=sorted({p for e in graph.edges for p in (e.pre_root_id, e.post_root_id) if p not in set(seeds)}),
        duration_sec=time.perf_counter() - t0,
    )


def run_full_verified_pipeline(
    task: BioBenchmarkTask, *, adapter: ConnectomeAdapter | None = None
) -> BioRunOutcome:
    """Full flywire-agent deterministic + IndependentVerifier + Manifest pipeline."""
    t0 = time.perf_counter()
    if adapter is not None:
        adapter.clear_request_log()
    try:
        bundle = run_pipeline(task.plan, adapter=adapter, static_dir=task.plan.snapshot.archive_path)
    except FlywireAgentDatasetError as exc:
        return BioRunOutcome(
            method="4_flywire_full_verified",
            task_id=task.task_id,
            rejected_invalid=True,
            reported_status="FAILED_REJECTED",
            provenance_complete=True,
            failure_reasons=[str(exc)],
            duration_sec=time.perf_counter() - t0,
        )
    status = bundle.verification.overall_status
    rejected = status in (ExecutionStatus.FAILED, ExecutionStatus.FAILED_VERIFICATION, ExecutionStatus.UNAVAILABLE)
    edges = {(e.pre_root_id, e.post_root_id, e.hop): e.synapse_count for e in bundle.graph.edges}
    seeds = set(bundle.graph.seed_root_ids)
    return BioRunOutcome(
        method="4_flywire_full_verified",
        task_id=task.task_id,
        rejected_invalid=rejected,
        false_success=(task.expects_rejection and not rejected),
        reported_status=status.value,
        resolved_ids=sorted(seeds),
        edges=edges,
        top_k_partners=sorted({p for e in bundle.graph.edges for p in (e.pre_root_id, e.post_root_id) if p not in seeds}),
        provenance_complete=bool(bundle.manifest.plan_hash_sha256),
        plan_hash_sha256=bundle.manifest.plan_hash_sha256,
        manifest_run_id=bundle.manifest.run_id,
        warnings=list(bundle.verification.warnings),
        failure_reasons=list(bundle.verification.errors),
        negative_disambiguation=bundle.verification.negative_result_disambiguation,
        duration_sec=time.perf_counter() - t0,
    )


def run_orchestrated_bio(
    task: BioBenchmarkTask, *, adapter: ConnectomeAdapter | None = None
) -> BioRunOutcome:
    """Optional LangGraph orchestration evaluated separately."""
    t0 = time.perf_counter()
    if adapter is not None:
        adapter.clear_request_log()
    raw_json = task.plan.model_dump_json()
    try:
        state = run_controlled_workflow(
            task.plan.question,
            mode=task.plan.snapshot.mode,
            version=task.plan.snapshot.materialization_version or 783,
            llm_planner=lambda _q: raw_json,
            adapter=adapter,
            static_dir=task.plan.snapshot.archive_path,
        )
    except FlywireAgentDatasetError as exc:
        return BioRunOutcome(
            method="5_flywire_orchestrated",
            task_id=task.task_id,
            rejected_invalid=True,
            reported_status="FAILED_REJECTED",
            provenance_complete=True,
            failure_reasons=[str(exc)],
            duration_sec=time.perf_counter() - t0,
        )
    bundle = state["bundle"]
    assert bundle is not None
    status = bundle.verification.overall_status
    rejected = status in (ExecutionStatus.FAILED, ExecutionStatus.FAILED_VERIFICATION, ExecutionStatus.UNAVAILABLE)
    edges = {(e.pre_root_id, e.post_root_id, e.hop): e.synapse_count for e in bundle.graph.edges}
    seeds = set(bundle.graph.seed_root_ids)
    return BioRunOutcome(
        method="5_flywire_orchestrated",
        task_id=task.task_id,
        rejected_invalid=rejected,
        false_success=(task.expects_rejection and not rejected),
        reported_status=status.value,
        resolved_ids=sorted(seeds),
        edges=edges,
        top_k_partners=sorted({p for e in bundle.graph.edges for p in (e.pre_root_id, e.post_root_id) if p not in seeds}),
        provenance_complete=bool(bundle.manifest.plan_hash_sha256),
        plan_hash_sha256=bundle.manifest.plan_hash_sha256,
        manifest_run_id=bundle.manifest.run_id,
        warnings=list(bundle.verification.warnings),
        failure_reasons=list(bundle.verification.errors),
        negative_disambiguation=bundle.verification.negative_result_disambiguation,
        duration_sec=time.perf_counter() - t0,
    )
