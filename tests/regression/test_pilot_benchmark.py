"""Regression test verifying the benchmark 15-task pilot stability and targets."""

from __future__ import annotations

from pathlib import Path

from benchmarks.baselines.methods import run_full_deterministic_engine
from benchmarks.runner import run_pilot_benchmark
from benchmarks.tasks.pilot_15 import get_pilot_15_tasks


def test_pilot_benchmark_15_regression(tmp_path: Path) -> None:
    tasks = get_pilot_15_tasks()
    for t in tasks:
        outcome = run_full_deterministic_engine(t)
        assert outcome.reported_status == t.expected_status.value, (
            f"Task {t.task_id}: expected {t.expected_status.value}, got {outcome.reported_status}"
        )

    res = run_pilot_benchmark(out_dir=tmp_path / "bench")
    full = res["methods"]["5_flywire_full_deterministic"]
    naive = res["methods"]["1_unpinned_lookup"]
    largest_overlap = res["methods"]["2_largest_overlap"]

    assert full["tasks_evaluated"] == 15
    assert full["uncaught_execution_failures"] == 0
    assert full["silent_wrong_id_mappings"] == 0
    assert full["ambiguity_recall"] == 1.0
    assert full["mean_top_k_partner_precision"] >= 0.95
    assert full["mean_top_k_partner_recall"] >= 0.95
    assert full["edge_weight_agreement"] == 1.0
    assert full["qc_f1"] == 1.0
    assert full["provenance_completeness_rate"] == 1.0
    assert full["scene_validity_rate"] == 1.0

    # Confirm baseline methods exhibit the exact reliability failures hypothesized
    assert naive["silent_wrong_id_mappings"] > 0
    assert largest_overlap["silent_wrong_id_mappings"] > 0
