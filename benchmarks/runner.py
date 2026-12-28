"""Pilot runner executing all 15 the benchmark tasks across 6 baseline & proposed methods."""

from __future__ import annotations

import json
import tracemalloc
from pathlib import Path
from typing import Any

from benchmarks.baselines.methods import (
    run_full_deterministic_engine,
    run_largest_overlap_baseline,
    run_no_self_heal_engine,
    run_orchestrated_engine,
    run_static_export_baseline,
    run_unpinned_lookup_baseline,
)
from benchmarks.metrics.evaluator import evaluate_method_outcomes
from benchmarks.tasks.pilot_15 import get_pilot_15_tasks


def run_pilot_benchmark(out_dir: Path | str | None = None) -> dict[str, Any]:
    """Run all 15 the benchmark pilot tasks across all 6 comparison baselines."""
    tasks = get_pilot_15_tasks()
    runners = [
        ("1_unpinned_lookup", run_unpinned_lookup_baseline),
        ("2_largest_overlap", run_largest_overlap_baseline),
        ("3_static_export", run_static_export_baseline),
        ("4_flywire_no_self_heal", run_no_self_heal_engine),
        ("5_flywire_full_deterministic", run_full_deterministic_engine),
        ("6_flywire_orchestrated", run_orchestrated_engine),
    ]

    results: dict[str, Any] = {
        "benchmark": "pilot-15",
        "note": (
            "15-task pilot suite combining controlled synthetic drift/QC cases (n=14) "
            "and verified biological v783 metadata excerpt (n=1). Results must not be "
            "over-generalized beyond evaluated tasks."
        ),
        "methods": {},
    }

    for name, fn in runners:
        tracemalloc.start()
        outcomes = [fn(t) for t in tasks]
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        metrics = evaluate_method_outcomes(tasks, outcomes)
        metrics["peak_traced_memory_kb"] = round(peak_bytes / 1024.0, 2)
        results["methods"][name] = metrics

    if out_dir is not None:
        target = Path(out_dir)
        target.mkdir(parents=True, exist_ok=True)
        (target / "pilot_results.json").write_text(
            json.dumps(results, indent=2), encoding="utf-8"
        )
    return results
