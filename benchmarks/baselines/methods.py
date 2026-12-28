"""Independent ground-truth and conventional baseline harnesses (decoupled from flywire_agent)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from benchmarks.tasks.pilot_15 import BenchmarkTask

from flywire_agent.datasets.base import create_adapter
from flywire_agent.datasets.errors import SnapshotUnavailableError
from flywire_agent.orchestration.graph import run_controlled_workflow
from flywire_agent.pipeline import run_pipeline
from flywire_agent.schemas.common import ExecutionStatus, ResolutionPolicyMode
from flywire_agent.schemas.plan import ResolutionPolicy


@dataclass
class BaselineRunOutcome:
    method: str
    task_id: str
    uncaught_exception: bool = False
    exception_message: str | None = None
    reported_status: str = "UNKNOWN"
    resolved_ids: list[int] = field(default_factory=list)
    silent_wrong_id_mappings: int = 0
    ambiguity_detected: bool = False
    returned_partners: list[int] = field(default_factory=list)
    edge_weights: dict[tuple[int, int], int] = field(default_factory=dict)
    qc_flags: dict[int, str] = field(default_factory=dict)
    provenance_complete: bool = False
    scene_valid: bool = False
    human_intervention_needed: bool = False
    api_calls: int = 0
    duration_sec: float = 0.0


def _evaluate_silent_wrong_ids(task: BenchmarkTask, resolved_ids: list[int]) -> int:
    """Count silent wrong IDs: returning a resolved ID when task is ambiguous or unavailable, or wrong ID."""
    if task.expects_ambiguity or task.expects_unavailable:
        return len(resolved_ids)
    expected = set(task.expected_resolved_ids)
    if not expected:
        return 0
    return sum(1 for rid in resolved_ids if rid not in expected)


def run_unpinned_lookup_baseline(task: BenchmarkTask) -> BaselineRunOutcome:
    """Use the given IDs as they are: no version check, no QC, no verifier.

    A stand-in on synthetic data, not a run of CAVEclient.
    """
    t0 = time.perf_counter()
    plan = task.plan
    adapter = create_adapter(plan.snapshot)
    try:
        adapter.validate_snapshot(plan.snapshot)
    except SnapshotUnavailableError as exc:
        return BaselineRunOutcome(
            method="1_unpinned_lookup",
            task_id=task.task_id,
            uncaught_exception=True,
            exception_message=str(exc),
            reported_status="CRASHED",
            api_calls=len(adapter.get_request_log()),
            duration_sec=time.perf_counter() - t0,
        )

    # Naive script passes raw input root_ids directly to synapse query without checking stale drift
    raw_ids = list(plan.entities.root_ids)
    if not raw_ids and plan.entities.cell_types:
        anns = adapter.query_annotations(plan.entities, plan.snapshot)
        raw_ids = [int(a["root_id"]) for a in anns]
    rows, _ = adapter.query_edges(
        raw_ids,
        direction="both" if plan.traversal.mode in ("common_partners", "shortest_paths") else plan.traversal.mode,
        context=plan.snapshot,
        min_synapses=plan.traversal.min_synapses,
        neuropils=plan.traversal.neuropils or None,
        neurotransmitters=plan.traversal.neurotransmitters or None,
    )
    weights: dict[tuple[int, int], int] = {}
    partners: list[int] = []
    seed_set = set(raw_ids)
    for r in rows:
        pre, post = int(r["pre_root_id"]), int(r["post_root_id"])
        weights[(pre, post)] = weights.get((pre, post), 0) + int(r["syn_count"])
        partners.append(post if pre in seed_set else pre)

    # Naive script blindly treats any non-crashing query (even stale ID with 0 rows!) as "OK"
    wrong = len(raw_ids) if task.is_stale_drift_case else _evaluate_silent_wrong_ids(task, raw_ids)
    return BaselineRunOutcome(
        method="1_unpinned_lookup",
        task_id=task.task_id,
        reported_status="OK_UNVERIFIED",
        resolved_ids=raw_ids,
        silent_wrong_id_mappings=wrong,
        ambiguity_detected=False,
        returned_partners=sorted(set(partners)),
        edge_weights=weights,
        api_calls=len(adapter.get_request_log()),
        duration_sec=time.perf_counter() - t0,
    )


def run_largest_overlap_baseline(task: BenchmarkTask) -> BaselineRunOutcome:
    """Always take the candidate with the largest overlap when an ID was split.

    A stand-in on synthetic data for that one rule, not a run of fafbseg.
    """
    t0 = time.perf_counter()
    plan = task.plan
    adapter = create_adapter(plan.snapshot)
    try:
        adapter.validate_snapshot(plan.snapshot)
    except SnapshotUnavailableError as exc:
        return BaselineRunOutcome(
            method="2_largest_overlap",
            task_id=task.task_id,
            uncaught_exception=True,
            exception_message=str(exc),
            reported_status="CRASHED",
            api_calls=len(adapter.get_request_log()),
            duration_sec=time.perf_counter() - t0,
        )

    resolved: list[int] = []
    for rid in plan.entities.root_ids:
        lin = adapter.resolve_root_lineage(
            rid, plan.entities.source_materialization, plan.snapshot.materialization_version
        )
        if lin.candidate_root_ids:
            best = max(lin.candidate_root_ids, key=lambda c: lin.overlap_scores.get(c, 0.0))
            resolved.append(best)
    if not resolved and plan.entities.cell_types:
        anns = adapter.query_annotations(plan.entities, plan.snapshot)
        resolved = [int(a["root_id"]) for a in anns]

    rows, _ = adapter.query_edges(
        resolved,
        direction="both" if plan.traversal.mode in ("common_partners", "shortest_paths") else plan.traversal.mode,
        context=plan.snapshot,
        min_synapses=plan.traversal.min_synapses,
        neuropils=plan.traversal.neuropils or None,
        neurotransmitters=plan.traversal.neurotransmitters or None,
    )
    weights: dict[tuple[int, int], int] = {}
    partners: list[int] = []
    seed_set = set(resolved)
    for r in rows:
        pre, post = int(r["pre_root_id"]), int(r["post_root_id"])
        weights[(pre, post)] = weights.get((pre, post), 0) + int(r["syn_count"])
        partners.append(post if pre in seed_set else pre)

    wrong = _evaluate_silent_wrong_ids(task, resolved)
    return BaselineRunOutcome(
        method="2_largest_overlap",
        task_id=task.task_id,
        reported_status="OK_UNVERIFIED",
        resolved_ids=resolved,
        silent_wrong_id_mappings=wrong,
        ambiguity_detected=False,  # silently picked largest L2 overlap!
        returned_partners=sorted(set(partners)),
        edge_weights=weights,
        api_calls=len(adapter.get_request_log()),
        duration_sec=time.perf_counter() - t0,
    )


def run_static_export_baseline(task: BenchmarkTask) -> BaselineRunOutcome:
    """Simulate static Codex/Zenodo CSV export lookup without lineage or QC."""
    t0 = time.perf_counter()
    plan = task.plan
    adapter = create_adapter(plan.snapshot)
    if plan.snapshot.materialization_version != 783:
        return BaselineRunOutcome(
            method="3_static_export",
            task_id=task.task_id,
            reported_status="UNSUPPORTED_VERSION",
            duration_sec=time.perf_counter() - t0,
        )
    raw_ids = list(plan.entities.root_ids)
    if not raw_ids and plan.entities.cell_types:
        anns = adapter.query_annotations(plan.entities, plan.snapshot)
        raw_ids = [int(a["root_id"]) for a in anns]
    rows, _ = adapter.query_edges(
        raw_ids,
        direction="both" if plan.traversal.mode in ("common_partners", "shortest_paths") else plan.traversal.mode,
        context=plan.snapshot,
        min_synapses=plan.traversal.min_synapses,
        neuropils=plan.traversal.neuropils or None,
        neurotransmitters=plan.traversal.neurotransmitters or None,
    )
    weights: dict[tuple[int, int], int] = {}
    partners: list[int] = []
    seed_set = set(raw_ids)
    for r in rows:
        pre, post = int(r["pre_root_id"]), int(r["post_root_id"])
        weights[(pre, post)] = weights.get((pre, post), 0) + int(r["syn_count"])
        partners.append(post if pre in seed_set else pre)

    wrong = len(raw_ids) if task.is_stale_drift_case else _evaluate_silent_wrong_ids(task, raw_ids)
    return BaselineRunOutcome(
        method="3_static_export",
        task_id=task.task_id,
        reported_status="OK_STATIC",
        resolved_ids=raw_ids,
        silent_wrong_id_mappings=wrong,
        returned_partners=sorted(set(partners)),
        edge_weights=weights,
        api_calls=len(adapter.get_request_log()),
        duration_sec=time.perf_counter() - t0,
    )


def _outcome_from_bundle(method: str, task: BenchmarkTask, bundle: Any, duration: float) -> BaselineRunOutcome:
    resolved = sorted(
        {e.resolved_root_id for e in bundle.resolution.entities if e.resolved_root_id is not None}
    )
    seeds = set(bundle.graph.seed_root_ids)
    partners: list[int] = []
    weights: dict[tuple[int, int], int] = {}
    for e in bundle.graph.edges:
        weights[(e.pre_root_id, e.post_root_id)] = e.synapse_count
        if e.pre_root_id in seeds:
            partners.append(e.post_root_id)
        if e.post_root_id in seeds:
            partners.append(e.pre_root_id)
    qc_flags = {q.root_id: q.qc_status.value for q in bundle.qc.results}
    scene_meta = bundle.scene.get("flywire_agent_metadata", {}) if bundle.scene else {}
    scene_valid = bool(
        bundle.scene
        and scene_meta.get("coordinate_space") == bundle.manifest.coordinate_metadata.space.value
        and all(
            isinstance(seg, str)
            for layer in bundle.scene.get("layers", [])
            if layer.get("type") == "segmentation"
            for seg in layer.get("segments", [])
        )
    )
    wrong = _evaluate_silent_wrong_ids(task, resolved)
    prov_ok = bool(
        bundle.manifest.run_id
        and bundle.manifest.plan_hash_sha256
        and bundle.manifest.package_version
        and bundle.manifest.coordinate_metadata
    )
    return BaselineRunOutcome(
        method=method,
        task_id=task.task_id,
        reported_status=bundle.verification.overall_status.value,
        resolved_ids=resolved,
        silent_wrong_id_mappings=wrong,
        ambiguity_detected=(bundle.verification.overall_status == ExecutionStatus.AMBIGUOUS),
        returned_partners=sorted(set(partners)),
        edge_weights=weights,
        qc_flags=qc_flags,
        provenance_complete=prov_ok,
        scene_valid=scene_valid,
        human_intervention_needed=(bundle.verification.overall_status == ExecutionStatus.AMBIGUOUS),
        api_calls=len(bundle.manifest.api_request_metadata),
        duration_sec=duration,
    )


def run_no_self_heal_engine(task: BenchmarkTask) -> BaselineRunOutcome:
    """Our deterministic engine WITHOUT lineage reconciliation (ablated control)."""
    t0 = time.perf_counter()
    # Strip source_materialization so resolver doesn't reconcile historical drift
    ablated_plan = task.plan.model_copy(
        update={
            "entities": task.plan.entities.model_copy(update={"source_materialization": None}),
            "resolution_policy": ResolutionPolicy(mode=ResolutionPolicyMode.LARGEST_L2_DIAGNOSTIC),
        }
    )
    bundle = run_pipeline(ablated_plan)
    return _outcome_from_bundle("4_flywire_no_self_heal", task, bundle, time.perf_counter() - t0)


def run_full_deterministic_engine(task: BenchmarkTask) -> BaselineRunOutcome:
    """Complete deterministic flywire-agent engine."""
    t0 = time.perf_counter()
    bundle = run_pipeline(task.plan)
    return _outcome_from_bundle("5_flywire_full_deterministic", task, bundle, time.perf_counter() - t0)


def run_orchestrated_engine(task: BenchmarkTask) -> BaselineRunOutcome:
    """Complete flywire-agent engine invoked via bounded orchestration wrapper."""
    t0 = time.perf_counter()
    # Preserve exact structured plan while exercising the LangGraph state machine
    raw_json = task.plan.model_dump_json()
    state = run_controlled_workflow(
        task.plan.question,
        mode=task.plan.snapshot.mode,
        version=task.plan.snapshot.materialization_version or 783,
        source_version=task.plan.entities.source_materialization,
        llm_planner=lambda _q: raw_json,
        static_dir=task.plan.snapshot.archive_path,
    )
    bundle = state["bundle"]
    assert bundle is not None
    return _outcome_from_bundle("6_flywire_orchestrated", task, bundle, time.perf_counter() - t0)
