"""Controlled ablation experiments for Research Hypothesis H1.

Evaluates:
1. With vs. without version reconciliation.
2. With vs. without fail-closed ambiguity handling.
3. With vs. without stratified morphological QC vs. universal global thresholds.
4. Fixed-snapshot replay vs. cross-version live drift (v630 -> v783 -> v810).
5. Deterministic execution vs. typed LLM orchestration.
6. Cold-cache vs. warm-cache latency.
7. Varying traversal sizes (1-hop, 2-hop, 3-hop; top_k=1..50).
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from benchmarks.runner import run_pilot_benchmark

from flywire_agent.datasets.base import create_adapter
from flywire_agent.morphology.qc import MorphologyQC
from flywire_agent.orchestration.graph import run_controlled_workflow
from flywire_agent.pipeline import replay_bundle, run_pipeline
from flywire_agent.schemas.common import (
    DatasetId,
    DatasetMode,
    QCStatus,
    ResolutionPolicyMode,
    SnapshotContext,
)
from flywire_agent.schemas.plan import (
    EntityQuerySpec,
    ExecutionPlan,
    QCConfig,
    ResolutionPolicy,
    TraversalSpec,
)
from flywire_agent.storage.cache import LocalCache


def experiment_qc_stratification() -> dict[str, Any]:
    """Compare stratified (super_class) QC vs. naive global cable threshold (e.g. >= 60 um)."""
    ctx = SnapshotContext(
        dataset=DatasetId.FAFB_FLYWIRE, mode=DatasetMode.SYNTHETIC_FIXTURE, materialization_version=783
    )
    adapter = create_adapter(ctx)
    qc = MorphologyQC(adapter)
    neurons = adapter.query_annotations(
        EntityQuerySpec(
            root_ids=[
                720575940990000001,  # valid LC4
                720575940990000005,  # valid compact KCab-p (negative control)
                720575940990000008,  # outlier_seg PEN_a
                720575940990000009,  # orphan fragment
                720575940990000010,  # outlier_seg false merge
            ]
        ),
        ctx,
    )
    ground_truth_anomaly = {
        720575940990000001: False,
        720575940990000005: False,  # compact Kenyon cell is VALID
        720575940990000008: True,
        720575940990000009: True,
        720575940990000010: True,
    }

    strat_report = qc.assess_neurons(neurons, QCConfig(enabled=True, stratify_by="super_class"), ctx)
    global_report = qc.assess_neurons(
        neurons,
        QCConfig(enabled=True, stratify_by="global", min_cable_length_um=60.0),
        ctx,
    )

    def _score(rep: Any) -> dict[str, Any]:
        tp = fp = fn = tn = 0
        for r in rep.results:
            pred = r.qc_status != QCStatus.PASSED
            truth = ground_truth_anomaly[r.root_id]
            if pred and truth:
                tp += 1
            elif pred and not truth:
                fp += 1
            elif not pred and truth:
                fn += 1
            else:
                tn += 1
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4)}

    return {
        "stratified_super_class": _score(strat_report),
        "naive_global_min60um": _score(global_report),
    }


def experiment_ambiguity_policy() -> dict[str, Any]:
    """Compare fail_closed vs. largest_l2_diagnostic on split cases (55/45 and 92/8)."""
    results: dict[str, Any] = {}
    for policy_mode, auto_select in (
        (ResolutionPolicyMode.FAIL_CLOSED, False),
        (ResolutionPolicyMode.LARGEST_L2_DIAGNOSTIC, True),
    ):
        silent_errors = 0
        quarantined = 0
        for rid in (720575940990630010, 720575940990630020):
            plan = ExecutionPlan(
                question=f"Abiguity ablation {rid}",
                snapshot=SnapshotContext(
                    dataset=DatasetId.FAFB_FLYWIRE,
                    mode=DatasetMode.SYNTHETIC_FIXTURE,
                    materialization_version=783,
                ),
                entities=EntityQuerySpec(root_ids=[rid], source_materialization=630),
                resolution_policy=ResolutionPolicy(
                    mode=policy_mode,
                    allow_one_to_many_auto_select=auto_select,
                    min_l2_overlap=0.50,
                ),
            )
            bundle = run_pipeline(plan)
            if bundle.resolution.has_ambiguities:
                quarantined += 1
            else:
                silent_errors += 1
        results[policy_mode.value] = {
            "quarantined_ambiguous": quarantined,
            "auto_selected_split_candidates": silent_errors,
        }
    return results


def experiment_replay_vs_migration(tmp_dir: Path) -> dict[str, Any]:
    """Compare deterministic v783 replay vs. explicit migration to v810."""
    plan = ExecutionPlan(
        question="Replay vs migration on LC4",
        snapshot=SnapshotContext(
            dataset=DatasetId.FAFB_FLYWIRE,
            mode=DatasetMode.SYNTHETIC_FIXTURE,
            materialization_version=783,
        ),
        entities=EntityQuerySpec(root_ids=[720575940990000001]),
        traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5),
    )
    bundle_dir = tmp_dir / "exp_v783"
    run_pipeline(plan, out_dir=bundle_dir, run_id="exp_v783_base")
    _, replay_diff = replay_bundle(bundle_dir, out_dir=tmp_dir / "exp_v783_replay")
    migrated, mig_diff = replay_bundle(
        bundle_dir, out_dir=tmp_dir / "exp_v810_mig", allow_migration_to_version=810
    )
    return {
        "exact_replay_edge_match": replay_diff["exact_edge_match"],
        "migration_v810_reconciled_ids": [
            str(e.resolved_root_id) for e in migrated.resolution.entities
        ],
        "migration_is_migration_flag": migrated.manifest.is_migration,
        "migration_edge_match_with_v783": mig_diff["exact_edge_match"],
    }


def experiment_cache_and_traversal_sizes(tmp_dir: Path) -> dict[str, Any]:
    """Measure cold vs. warm cache lookup and multi-hop traversal scaling."""
    cache = LocalCache(cache_dir=tmp_dir / "cache")
    t0 = time.perf_counter()
    _ = cache.get("bench", {"k": "edge_matrix"})
    cache.set("bench", {"k": "edge_matrix"}, {"edges": list(range(500))})
    cold_ms = (time.perf_counter() - t0) * 1000.0

    t1 = time.perf_counter()
    hit = cache.get("bench", {"k": "edge_matrix"})
    warm_ms = (time.perf_counter() - t1) * 1000.0

    hop_scaling: dict[str, Any] = {}
    for hops in (1, 2, 3):
        plan = ExecutionPlan(
            question=f"Hop scaling {hops}",
            snapshot=SnapshotContext(
                dataset=DatasetId.FAFB_FLYWIRE,
                mode=DatasetMode.SYNTHETIC_FIXTURE,
                materialization_version=783,
            ),
            entities=EntityQuerySpec(root_ids=[720575940990000001]),
            traversal=TraversalSpec(mode="downstream", hops=hops, min_synapses=1),
        )
        t_h = time.perf_counter()
        b = run_pipeline(plan)
        hop_scaling[f"hops_{hops}"] = {
            "nodes": len(b.graph.node_ids),
            "edges": len(b.graph.edges),
            "duration_ms": round((time.perf_counter() - t_h) * 1000.0, 3),
        }

    # Deterministic vs orchestrated parity
    det_b = run_pipeline(
        ExecutionPlan(
            question="Trace 2-hop downstream pathway from LC4 with min_synapses=5",
            snapshot=SnapshotContext(
                dataset=DatasetId.FAFB_FLYWIRE,
                mode=DatasetMode.SYNTHETIC_FIXTURE,
                materialization_version=783,
            ),
            entities=EntityQuerySpec(cell_types=["LC4"]),
            traversal=TraversalSpec(mode="downstream", hops=2, min_synapses=5),
        )
    )
    orch_s = run_controlled_workflow(
        "Trace 2-hop downstream pathway from LC4 with min_synapses=5",
        mode=DatasetMode.SYNTHETIC_FIXTURE,
        version=783,
    )
    orch_b = orch_s["bundle"]
    assert orch_b is not None
    parity = [(e.pre_root_id, e.post_root_id, e.synapse_count) for e in det_b.graph.edges] == [
        (e.pre_root_id, e.post_root_id, e.synapse_count) for e in orch_b.graph.edges
    ]

    return {
        "cold_cache_ms": round(cold_ms, 3),
        "warm_cache_ms": round(warm_ms, 3),
        "cache_hit_ok": hit is not None,
        "hop_scaling": hop_scaling,
        "deterministic_vs_orchestrated_edge_parity": parity,
    }


def run_all_experiments(out_dir: Path | str = Path("experiments/results")) -> dict[str, Any]:
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    pilot = run_pilot_benchmark(out_dir=target)
    report = {
        "pilot_benchmark": pilot,
        "ablation_qc_stratification": experiment_qc_stratification(),
        "ablation_ambiguity_policy": experiment_ambiguity_policy(),
        "ablation_replay_vs_migration": experiment_replay_vs_migration(target / "replay_exp"),
        "ablation_cache_and_traversal": experiment_cache_and_traversal_sizes(target / "cache_exp"),
    }
    (target / "ablation_results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    summary = run_all_experiments()
    print(json.dumps(summary, indent=2))
