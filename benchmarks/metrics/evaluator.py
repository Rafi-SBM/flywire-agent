"""Aggregate the benchmark metrics across all evaluated methods."""

from __future__ import annotations

import statistics
from typing import Any

from benchmarks.baselines.methods import BaselineRunOutcome
from benchmarks.tasks.pilot_15 import BenchmarkTask


def evaluate_method_outcomes(
    tasks: list[BenchmarkTask],
    outcomes: list[BaselineRunOutcome],
) -> dict[str, Any]:
    """Compute exact pilot metrics without overstating statistical significance."""
    by_id = {t.task_id: t for t in tasks}
    n = len(outcomes)
    uncaught_failures = sum(1 for o in outcomes if o.uncaught_exception)
    silent_wrong_total = sum(o.silent_wrong_id_mappings for o in outcomes)

    ambig_tasks = [t for t in tasks if t.expects_ambiguity]
    ambig_tp = sum(
        1 for o in outcomes if by_id[o.task_id].expects_ambiguity and o.ambiguity_detected
    )
    ambig_fp = sum(
        1 for o in outcomes if not by_id[o.task_id].expects_ambiguity and o.ambiguity_detected
    )
    ambig_recall = ambig_tp / len(ambig_tasks) if ambig_tasks else 1.0
    ambig_precision = ambig_tp / (ambig_tp + ambig_fp) if (ambig_tp + ambig_fp) else (1.0 if not ambig_tasks else 0.0)

    # Mapping coverage on tasks with expected resolved IDs
    total_expected_ids = sum(len(by_id[o.task_id].expected_resolved_ids) for o in outcomes)
    matched_ids = sum(
        len(set(o.resolved_ids) & set(by_id[o.task_id].expected_resolved_ids))
        for o in outcomes
    )
    mapping_coverage = matched_ids / total_expected_ids if total_expected_ids else 1.0

    # Top-k partner precision & recall
    partner_precisions: list[float] = []
    partner_recalls: list[float] = []
    edge_agreements: list[float] = []
    for o in outcomes:
        t = by_id[o.task_id]
        if t.expected_top_k_partners:
            exp_p = set(t.expected_top_k_partners)
            got_p = set(o.returned_partners)
            partner_precisions.append(len(exp_p & got_p) / len(got_p) if got_p else 0.0)
            partner_recalls.append(len(exp_p & got_p) / len(exp_p))
        if t.expected_edge_weights:
            matches = sum(
                1 for k, w in t.expected_edge_weights.items() if o.edge_weights.get(k) == w
            )
            edge_agreements.append(matches / len(t.expected_edge_weights))

    # QC F1 on tasks with expected_qc_flags
    qc_tp = qc_fp = qc_fn = 0
    for o in outcomes:
        t = by_id[o.task_id]
        for rid, exp_status in t.expected_qc_flags.items():
            got = o.qc_flags.get(rid)
            exp_anom = exp_status.value != "passed"
            got_anom = got is not None and got != "passed"
            if exp_anom and got_anom:
                qc_tp += 1
            elif not exp_anom and got_anom:
                qc_fp += 1
            elif exp_anom and not got_anom:
                qc_fn += 1
    qc_prec = qc_tp / (qc_tp + qc_fp) if (qc_tp + qc_fp) else 0.0
    qc_rec = qc_tp / (qc_tp + qc_fn) if (qc_tp + qc_fn) else 0.0
    qc_f1 = (2 * qc_prec * qc_rec / (qc_prec + qc_rec)) if (qc_prec + qc_rec) else 0.0

    durations_ms = sorted(o.duration_sec * 1000.0 for o in outcomes)
    p50_ms = statistics.median(durations_ms) if durations_ms else 0.0
    p95_idx = min(len(durations_ms) - 1, int(0.95 * len(durations_ms))) if durations_ms else 0
    p95_ms = durations_ms[p95_idx] if durations_ms else 0.0

    return {
        "tasks_evaluated": n,
        "uncaught_execution_failures": uncaught_failures,
        "silent_wrong_id_mappings": silent_wrong_total,
        "ambiguity_precision": round(ambig_precision, 4),
        "ambiguity_recall": round(ambig_recall, 4),
        "mapping_coverage": round(mapping_coverage, 4),
        "mean_top_k_partner_precision": round(statistics.mean(partner_precisions), 4) if partner_precisions else 0.0,
        "mean_top_k_partner_recall": round(statistics.mean(partner_recalls), 4) if partner_recalls else 0.0,
        "edge_weight_agreement": round(statistics.mean(edge_agreements), 4) if edge_agreements else 0.0,
        "qc_precision": round(qc_prec, 4),
        "qc_recall": round(qc_rec, 4),
        "qc_f1": round(qc_f1, 4),
        "provenance_completeness_rate": round(sum(1 for o in outcomes if o.provenance_complete) / n, 4) if n else 0.0,
        "scene_validity_rate": round(sum(1 for o in outcomes if o.scene_valid) / n, 4) if n else 0.0,
        "human_intervention_rate": round(sum(1 for o in outcomes if o.human_intervention_needed) / n, 4) if n else 0.0,
        "total_api_calls": sum(o.api_calls for o in outcomes),
        "latency_p50_ms": round(p50_ms, 3),
        "latency_p95_ms": round(p95_ms, 3),
    }
