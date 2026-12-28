"""Controlled LangGraph orchestration over deterministic typed execution plans.

The LLM (or deterministic rule planner) may propose a typed ExecutionPlan JSON,
but NEVER executes arbitrary code, NEVER relaxes filters, NEVER picks ambiguous
biological IDs, and NEVER determines verification status.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypedDict

from flywire_agent.datasets.base import ConnectomeAdapter, create_adapter
from flywire_agent.orchestration.check_topology import check_topology
from flywire_agent.orchestration.render_scene import render_scene
from flywire_agent.orchestration.resolve_neurons import resolve_neurons
from flywire_agent.orchestration.trace_pathways import trace_pathways
from flywire_agent.provenance.manifest import (
    build_manifest,
    render_markdown_report,
    write_artifact_bundle,
)
from flywire_agent.schemas.common import (
    DatasetId,
    DatasetMode,
    ExecutionStatus,
    SnapshotContext,
    parse_segment_id,
)
from flywire_agent.schemas.plan import (
    EntityQuerySpec,
    ExecutionPlan,
    QCConfig,
    ResolutionPolicy,
    TraversalSpec,
)
from flywire_agent.schemas.results import (
    CompletenessMetadata,
    ConnectivityResult,
    PipelineRunBundle,
    QCReport,
    ResolutionReport,
    VerificationReport,
)
from flywire_agent.verification.verifier import IndependentVerifier

ROOT_ID_RE = re.compile(r"\b720575940\d{9}\b")
QUOTED_CELL_TYPE_RE = re.compile(r"['\"]([A-Za-z][A-Za-z0-9_\-+/]{1,24})['\"]")
COMMON_CELL_TYPE_TOKENS = (
    "DNp01",
    "LC4",
    "LPLC2",
    "KCab-p",
    "MBON01",
    "EPG",
    "PEN_a",
)


class AgentGraphState(TypedDict, total=False):
    question: str
    mode: str
    version: int
    source_version: int | None
    plan: ExecutionPlan | None
    plan_valid: bool
    resolution: ResolutionReport | None
    graph: ConnectivityResult | None
    qc: QCReport | None
    scene: dict[str, Any]
    verification: VerificationReport | None
    bundle: PipelineRunBundle | None
    clarification_required: bool
    clarification_message: str | None
    tool_calls: int
    max_tool_calls: int
    error: str | None
    started_at: float


def deterministic_plan_from_question(
    question: str,
    *,
    mode: DatasetMode = DatasetMode.SYNTHETIC_FIXTURE,
    version: int = 783,
    source_version: int | None = None,
) -> ExecutionPlan:
    """Parse a research question deterministically into a typed ExecutionPlan without any LLM."""
    q_lower = question.lower()
    root_ids = [parse_segment_id(m) for m in ROOT_ID_RE.findall(question)]
    cell_types = QUOTED_CELL_TYPE_RE.findall(question)
    for ct in COMMON_CELL_TYPE_TOKENS:
        if ct.lower() in q_lower and ct not in cell_types:
            cell_types.append(ct)
    if not root_ids and not cell_types:
        cell_types = ["DNp01"]

    direction: str = "downstream"
    if "common" in q_lower:
        direction = "common_partners"
    elif "shortest" in q_lower:
        direction = "shortest_paths"
    elif "upstream" in q_lower:
        direction = "upstream"
    elif "both" in q_lower:
        direction = "both"
    elif "downstream" in q_lower:
        direction = "downstream"

    hops = 2 if ("2-hop" in q_lower or "two-hop" in q_lower or "multi-hop" in q_lower) else 1
    min_syn = 5
    m_syn = re.search(r"min(?:imum)?\s*syn(?:apses)?\s*[=:]?\s*(\d+)", q_lower)
    if m_syn:
        min_syn = max(1, int(m_syn.group(1)))

    nts: list[str] = []
    for nt in ("acetylcholine", "gaba", "glutamate", "dopamine", "serotonin", "octopamine"):
        if nt in q_lower:
            nts.append(nt)

    return ExecutionPlan(
        question=question,
        snapshot=SnapshotContext(
            dataset=DatasetId.FAFB_FLYWIRE,
            mode=mode,
            materialization_version=version,
        ),
        entities=EntityQuerySpec(
            root_ids=root_ids,
            cell_types=cell_types,
            source_materialization=source_version,
        ),
        resolution_policy=ResolutionPolicy(),
        traversal=TraversalSpec(
            mode=direction,  # type: ignore[arg-type]
            hops=hops,
            min_synapses=min_syn,
            neurotransmitters=nts,
        ),
        qc=QCConfig(enabled=True, stratify_by="super_class"),
    )


def parse_llm_plan_json(
    raw_json: str,
    *,
    expected_snapshot: SnapshotContext,
) -> ExecutionPlan:
    """Strictly validate an LLM-proposed plan JSON and prevent silent snapshot overrides."""
    payload = json.loads(raw_json)
    plan = ExecutionPlan.model_validate(payload)
    # Enforce immutable snapshot pinning so LLM cannot silently alter dataset/version
    if (
        plan.snapshot.dataset != expected_snapshot.dataset
        or plan.snapshot.mode != expected_snapshot.mode
        or plan.snapshot.materialization_version != expected_snapshot.materialization_version
    ):
        raise ValueError(
            "LLM proposed plan attempted to change pinned dataset/mode/materialization_version."
        )
    if plan.target_snapshot is not None and (
        plan.target_snapshot.dataset != expected_snapshot.dataset
        or plan.target_snapshot.mode != expected_snapshot.mode
        or plan.target_snapshot.materialization_version != expected_snapshot.materialization_version
    ):
        raise ValueError(
            "LLM proposed plan attempted to alter snapshot via target_snapshot."
        )
    return plan


def run_controlled_workflow(
    question: str,
    *,
    mode: DatasetMode = DatasetMode.SYNTHETIC_FIXTURE,
    version: int = 783,
    source_version: int | None = None,
    llm_planner: Callable[[str], str] | None = None,
    adapter: ConnectomeAdapter | None = None,
    static_dir: Path | str | None = None,
    out_dir: Path | str | None = None,
    max_tool_calls: int = 12,
) -> AgentGraphState:
    """Run the bounded LangGraph workflow (falls back to direct state graph if langgraph absent)."""
    ctx = SnapshotContext(
        dataset=DatasetId.FAFB_FLYWIRE,
        mode=mode,
        materialization_version=version,
        archive_path=str(static_dir) if static_dir else None,
    )
    active_adapter = adapter or create_adapter(ctx, static_dir=static_dir)

    def _check_budget(state: AgentGraphState) -> int:
        calls = state.get("tool_calls", 0) + 1
        if calls > state.get("max_tool_calls", max_tool_calls):
            raise RuntimeError("Orchestration tool call budget exceeded.")
        return calls

    def node_plan(state: AgentGraphState) -> AgentGraphState:
        calls = _check_budget(state)
        if llm_planner is not None:
            raw = llm_planner(state["question"])
            plan = parse_llm_plan_json(raw, expected_snapshot=ctx)
        else:
            plan = deterministic_plan_from_question(
                state["question"],
                mode=mode,
                version=version,
                source_version=source_version,
            )
        return {**state, "plan": plan, "plan_valid": True, "tool_calls": calls}

    def node_resolve(state: AgentGraphState) -> AgentGraphState:
        calls = _check_budget(state)
        plan = state["plan"]
        assert plan is not None
        res = resolve_neurons(active_adapter, plan.entities, plan.snapshot, plan.resolution_policy)
        needs_clarification = res.has_ambiguities and not any(
            e.resolved_root_id is not None for e in res.entities
        )
        msg = None
        if needs_clarification:
            reasons = [e.ambiguity_reason for e in res.entities if e.ambiguity_reason]
            msg = "Clarification required due to ambiguous entity resolution: " + "; ".join(
                reasons
            )
        return {
            **state,
            "resolution": res,
            "clarification_required": needs_clarification,
            "clarification_message": msg,
            "tool_calls": calls,
        }

    def node_trace(state: AgentGraphState) -> AgentGraphState:
        calls = _check_budget(state)
        plan = state["plan"]
        res = state["resolution"]
        assert plan is not None and res is not None
        seeds = sorted({e.resolved_root_id for e in res.entities if e.resolved_root_id is not None})
        if state.get("clarification_required") or not seeds:
            graph = ConnectivityResult(
                seed_root_ids=[],
                node_ids=[],
                edges=[],
                completeness=CompletenessMetadata(
                    total_candidate_edges=0,
                    returned_edges=0,
                    pagination_complete=True,
                    empty_result_reason="clarification_required_or_no_resolved_seeds",
                ),
            )
        else:
            graph = trace_pathways(active_adapter, seeds, plan.traversal, plan.snapshot)
        return {**state, "graph": graph, "tool_calls": calls}

    def node_qc(state: AgentGraphState) -> AgentGraphState:
        calls = _check_budget(state)
        plan = state["plan"]
        graph = state["graph"]
        assert plan is not None and graph is not None
        anns = (
            active_adapter.query_annotations(
                EntityQuerySpec(root_ids=graph.node_ids), plan.snapshot
            )
            if graph.node_ids
            else []
        )
        known = {int(a["root_id"]) for a in anns}
        for nid in graph.node_ids:
            if nid not in known:
                anns.append({"root_id": nid})
        qc = check_topology(active_adapter, anns, plan.qc, plan.snapshot)
        return {**state, "qc": qc, "tool_calls": calls}

    def node_render_and_verify(state: AgentGraphState) -> AgentGraphState:
        calls = _check_budget(state)
        plan = state["plan"]
        res = state["resolution"]
        graph = state["graph"]
        qc = state["qc"]
        assert plan is not None and res is not None and graph is not None and qc is not None
        coord_meta = active_adapter.get_coordinate_metadata()
        scene = (
            render_scene(
                context=plan.snapshot,
                coordinate_metadata=coord_meta,
                resolution=res,
                graph=graph,
                qc=qc,
            )
            if plan.render_scene
            else {}
        )
        run_id = f"orch_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"
        duration = time.perf_counter() - state.get("started_at", time.perf_counter())
        prelim = build_manifest(
            run_id=run_id,
            plan=plan,
            resolution=res,
            graph=graph,
            coordinate_metadata=coord_meta,
            api_request_metadata=active_adapter.get_request_log(),
            duration_sec=duration,
            verification_status=ExecutionStatus.FAILED,
            warnings=list(res.warnings) + list(graph.warnings) + list(qc.warnings),
            errors=[],
        )
        verif = IndependentVerifier().verify(
            plan=plan,
            resolution=res,
            graph=graph,
            qc=qc,
            manifest=prelim,
            scene=scene if plan.render_scene else None,
        )
        final_manifest = prelim.model_copy(
            update={
                "verification_status": verif.overall_status,
                "warnings": sorted(set(prelim.warnings + verif.warnings)),
                "errors": list(verif.errors),
            }
        )
        report_md = render_markdown_report(
            plan=plan,
            resolution=res,
            graph=graph,
            qc=qc,
            verification=verif,
            manifest=final_manifest,
        )
        bundle = PipelineRunBundle(
            plan=plan,
            resolution=res,
            graph=graph,
            qc=qc,
            verification=verif,
            manifest=final_manifest,
            scene=scene,
            report_markdown=report_md,
        )
        if out_dir is not None:
            persisted = write_artifact_bundle(bundle, out_dir)
            bundle = bundle.model_copy(update={"manifest": persisted})
        return {**state, "scene": scene, "verification": verif, "bundle": bundle, "tool_calls": calls}

    initial: AgentGraphState = {
        "question": question,
        "mode": mode.value,
        "version": version,
        "source_version": source_version,
        "tool_calls": 0,
        "max_tool_calls": max_tool_calls,
        "started_at": time.perf_counter(),
    }

    try:
        from langgraph.graph import END, StateGraph

        sg: Any = StateGraph(AgentGraphState)
        sg.add_node("plan", node_plan)
        sg.add_node("resolve", node_resolve)
        sg.add_node("trace", node_trace)
        sg.add_node("qc", node_qc)
        sg.add_node("verify_and_render", node_render_and_verify)
        sg.set_entry_point("plan")
        sg.add_edge("plan", "resolve")
        sg.add_edge("resolve", "trace")
        sg.add_edge("trace", "qc")
        sg.add_edge("qc", "verify_and_render")
        sg.add_edge("verify_and_render", END)
        compiled = sg.compile()
        result: AgentGraphState = compiled.invoke(initial)
        return result
    except ImportError:
        s = node_plan(initial)
        s = node_resolve(s)
        s = node_trace(s)
        s = node_qc(s)
        s = node_render_and_verify(s)
        return s
