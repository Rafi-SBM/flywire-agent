"""Runner and evaluator for the biological benchmark (real FlyWire v783 biological circuits)."""

from __future__ import annotations

import json
import statistics
import time
import tracemalloc
from pathlib import Path
from typing import Any

from benchmarks.baselines.bio_methods import (
    BioRunOutcome,
    run_deterministic_engine_only,
    run_fafbseg_style_baseline,
    run_full_verified_pipeline,
    run_independent_direct_query,
    run_orchestrated_bio,
)
from benchmarks.bio_queries import BioBenchmarkTask, get_bio_benchmark_tasks
from benchmarks.ground_truth.bio_reference import IndependentBioReference
from flywire_agent.datasets.base import create_adapter


def score_bio_outcomes(
    tasks: list[BioBenchmarkTask],
    outcomes: list[BioRunOutcome],
    gt_by_id: dict[str, dict[str, Any]],
    *,
    include_per_query: bool = False,
) -> dict[str, Any]:
    by_task = {t.task_id: t for t in tasks}
    precisions: list[float] = []
    recalls: list[float] = []
    f1s: list[float] = []
    edge_agreements: list[float] = []
    missing_edges_total = 0
    dup_or_extra_edges_total = 0
    mapping_covs: list[float] = []
    lit_hits = 0
    lit_checks = 0
    false_success_count = 0
    invalid_expected = sum(1 for t in tasks if t.expects_rejection)
    invalid_rejected = 0
    bio_durs_ms: list[float] = []
    ctrl_durs_ms: list[float] = []
    per_query: list[dict[str, Any]] = []

    for o in outcomes:
        t = by_task[o.task_id]
        gt = gt_by_id[o.task_id]
        dur_ms = round(o.duration_sec * 1000.0, 2)
        if o.false_success:
            false_success_count += 1
        if t.expects_rejection:
            ctrl_durs_ms.append(dur_ms)
            if o.rejected_invalid:
                invalid_rejected += 1
            if include_per_query:
                per_query.append(
                    {
                        "task_id": t.task_id,
                        "category": "invalid_control",
                        "domain": t.domain,
                        "publication": t.publication,
                        "hypothesis": t.plan.question,
                        "annotation_version": t.plan.snapshot.release_tag,
                        "input_seed_ids": [str(r) for r in t.plan.entities.root_ids],
                        "traversal_params": t.plan.traversal.model_dump(mode="json"),
                        "expected_status": t.expected_status.value,
                        "verification_status": o.reported_status,
                        "rejected_invalid": o.rejected_invalid,
                        "false_success": o.false_success,
                        "negative_disambiguation": o.negative_disambiguation,
                        "failure_reasons": o.failure_reasons,
                        "manifest_plan_hash_sha256": o.plan_hash_sha256,
                        "manifest_run_id": o.manifest_run_id,
                        "latency_ms": dur_ms,
                    }
                )
            continue

        bio_durs_ms.append(dur_ms)
        exp_edges: dict[tuple[int, int, int], int] = gt["edges"]
        got_edges = o.edges
        exp_keys = set(exp_edges)
        got_keys = set(got_edges)
        missing_edges_total += len(exp_keys - got_keys)
        dup_or_extra_edges_total += len(got_keys - exp_keys)
        edge_agree = (
            sum(1 for k, v in exp_edges.items() if got_edges.get(k) == v) / len(exp_edges)
            if exp_edges
            else (1.0 if not got_edges else 0.0)
        )
        edge_agreements.append(edge_agree)

        exp_p = set(gt["top_k_partners"])
        got_p = set(o.top_k_partners)
        p_val = (len(exp_p & got_p) / len(got_p) if got_p else 0.0) if exp_p else 1.0
        r_val = (len(exp_p & got_p) / len(exp_p)) if exp_p else 1.0
        f1_val = (2 * p_val * r_val / (p_val + r_val)) if (p_val + r_val) > 0 else 0.0
        if exp_p:
            precisions.append(p_val)
            recalls.append(r_val)
            f1s.append(f1_val)

        exp_seeds = set(gt["valid_seeds"])
        cov_val = (len(set(o.resolved_ids) & exp_seeds) / len(exp_seeds)) if exp_seeds else 0.0
        if exp_seeds:
            mapping_covs.append(cov_val)

        known_lit_found = False
        if t.expected_known_member_ids:
            lit_checks += 1
            known_lit_found = all(mid in got_p or mid in set(o.resolved_ids) for mid in t.expected_known_member_ids)
            if known_lit_found:
                lit_hits += 1

        if include_per_query:
            top_actual_edges = [
                {"pre": str(k[0]), "post": str(k[1]), "hop": k[2], "syn_count": v}
                for k, v in sorted(got_edges.items(), key=lambda kv: (-kv[1], kv[0][0], kv[0][1]))[:10]
            ]
            top_expected_edges = [
                {"pre": str(k[0]), "post": str(k[1]), "hop": k[2], "syn_count": v}
                for k, v in sorted(exp_edges.items(), key=lambda kv: (-kv[1], kv[0][0], kv[0][1]))[:10]
            ]
            per_query.append(
                {
                    "task_id": t.task_id,
                    "category": "valid_biological",
                    "domain": t.domain,
                    "publication": t.publication,
                    "hypothesis": t.plan.question,
                    "annotation_version": t.plan.snapshot.release_tag,
                    "input_seed_ids": [str(r) for r in t.plan.entities.root_ids],
                    "traversal_params": t.plan.traversal.model_dump(mode="json"),
                    "limitations": t.limitations,
                    "expected_edge_count": len(exp_edges),
                    "actual_edge_count": len(got_edges),
                    "expected_top5_edges": top_expected_edges[:5],
                    "actual_top5_edges": top_actual_edges[:5],
                    "literature_known_members": [str(m) for m in t.expected_known_member_ids],
                    "literature_known_members_found": known_lit_found if t.expected_known_member_ids else None,
                    "reference_precision": round(p_val, 4),
                    "reference_recall": round(r_val, 4),
                    "reference_f1": round(f1_val, 4),
                    "edge_weight_agreement": round(edge_agree, 4),
                    "verification_status": o.reported_status,
                    "warnings": o.warnings,
                    "failure_reasons": o.failure_reasons,
                    "manifest_plan_hash_sha256": o.plan_hash_sha256,
                    "manifest_run_id": o.manifest_run_id,
                    "latency_ms": dur_ms,
                }
            )

    all_durs = sorted(bio_durs_ms + ctrl_durs_ms)
    bio_sorted = sorted(bio_durs_ms)
    out: dict[str, Any] = {
        "tasks_evaluated": len(outcomes),
        "biological_tasks": len(outcomes) - invalid_expected,
        "invalid_control_tasks": invalid_expected,
        "invalid_queries_rejected": invalid_rejected,
        "invalid_control_rejection_rate": round(invalid_rejected / invalid_expected, 4) if invalid_expected else 0.0,
        "false_success_count": false_success_count,
        "uncaught_exceptions": sum(1 for o in outcomes if o.uncaught_exception),
        "mean_top_k_partner_precision": round(statistics.mean(precisions), 4) if precisions else 0.0,
        "mean_top_k_partner_recall": round(statistics.mean(recalls), 4) if recalls else 0.0,
        "mean_top_k_partner_f1": round(statistics.mean(f1s), 4) if f1s else 0.0,
        "exact_edge_count_agreement": round(statistics.mean(edge_agreements), 4) if edge_agreements else 0.0,
        "missing_edges_total": missing_edges_total,
        "extra_edges_total": dup_or_extra_edges_total,
        "mapping_coverage": round(statistics.mean(mapping_covs), 4) if mapping_covs else 0.0,
        "literature_member_hit_rate": round(lit_hits / lit_checks, 4) if lit_checks else None,
        "provenance_completeness_rate": round(
            sum(1 for o in outcomes if o.provenance_complete) / len(outcomes), 4
        )
        if outcomes
        else 0.0,
        "bio_latency_p50_ms": round(statistics.median(bio_sorted), 2) if bio_sorted else 0.0,
        "bio_latency_p95_ms": round(bio_sorted[min(len(bio_sorted) - 1, int(0.95 * len(bio_sorted)))], 2)
        if bio_sorted
        else 0.0,
        "latency_p50_ms": round(statistics.median(all_durs), 2) if all_durs else 0.0,
        "latency_p95_ms": round(all_durs[min(len(all_durs) - 1, int(0.95 * len(all_durs)))], 2) if all_durs else 0.0,
    }
    if include_per_query:
        out["per_query"] = per_query
    return out


def run_bio_benchmark(
    data_dir: Path | str = Path("data/flywire_v783"),
    out_dir: Path | str | None = Path("benchmarks/reports/bio"),
    *,
    include_per_query: bool = True,
) -> dict[str, Any]:
    tasks = get_bio_benchmark_tasks(data_dir)
    ref = IndependentBioReference(data_dir)
    t_ref0 = time.perf_counter()
    gt_by_id = {t.task_id: ref.evaluate_ground_truth(t) for t in tasks}
    ref_total_sec = time.perf_counter() - t_ref0

    t_cold0 = time.perf_counter()
    shared_adapter = create_adapter(tasks[0].plan.snapshot, static_dir=data_dir)
    _ = shared_adapter.query_annotations(tasks[0].plan.entities, tasks[0].plan.snapshot)
    _, _ = shared_adapter.query_edges(
        tasks[0].plan.entities.root_ids[:1],
        direction="downstream",
        context=tasks[0].plan.snapshot,
        min_synapses=5,
        limit=5,
    )
    adapter_cold_warmup_sec = time.perf_counter() - t_cold0

    runners = [
        ("1_independent_direct_static", lambda t: run_independent_direct_query(t, ref)),
        ("2_fafbseg_style_script", lambda t: run_fafbseg_style_baseline(t, adapter=shared_adapter)),
        ("3_deterministic_core_only", lambda t: run_deterministic_engine_only(t, adapter=shared_adapter)),
        ("4_flywire_full_verified", lambda t: run_full_verified_pipeline(t, adapter=shared_adapter)),
        ("5_flywire_orchestrated", lambda t: run_orchestrated_bio(t, adapter=shared_adapter)),
    ]

    summary: dict[str, Any] = {
        "benchmark": "bio-v783",
        "data_origin": "biological_flywire_v783_zenodo_10676866",
        "annotations_tag": "flyconnectome/flywire_annotations@v2.1.0",
        "note": (
            "Evaluated strictly on real FlyWire v783 data; never combined with synthetic the pilot benchmark. "
            "Separates agreement with IndependentBioReference (PyArrow/Pandas) from primary literature validation "
            "and invalid-query negative controls."
        ),
        "cold_adapter_warmup_ms": round(adapter_cold_warmup_sec * 1000.0, 2),
        "independent_reference_total_ms": round(ref_total_sec * 1000.0, 2),
        "methods": {},
    }
    for name, fn in runners:
        tracemalloc.start()
        outcomes = [fn(t) for t in tasks]
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        metrics = score_bio_outcomes(
            tasks,
            outcomes,
            gt_by_id,
            include_per_query=(include_per_query and name in ("1_independent_direct_static", "4_flywire_full_verified")),
        )
        metrics["peak_traced_memory_kb"] = round(peak_bytes / 1024.0, 2)
        summary["methods"][name] = metrics

    if out_dir is not None:
        target = Path(out_dir)
        target.mkdir(parents=True, exist_ok=True)
        (target / "bio_results.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8"
        )
    return summary
