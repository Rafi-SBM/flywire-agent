"""Controlled Scientific Baseline & Ablation Comparison.

Combines:
1. Real biological FlyWire v783 connectivity comparison (5 methods + verifier ablation)
2. Controlled synthetic drift/error baseline comparison (6 methods + ablations)

Strictly keeps synthetic and real biological metrics in separate sections.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from benchmarks.bio_runner import run_bio_benchmark
from experiments.run_ablations import run_all_experiments


def run_phase29(
    data_dir: Path = Path("data/flywire_v783"),
    out_path: Path = Path("experiments/results/bio_baselines_and_ablations.json"),
) -> dict[str, Any]:
    conn_path = data_dir / "proofread_connections_783.feather"
    if not conn_path.exists():
        raise FileNotFoundError(
            f"Verified real connectivity file missing: {conn_path}. acquire the v783 dataset first."
        )

    bio_summary = run_bio_benchmark(data_dir=data_dir, out_dir=out_path.parent / "bio_benchmark")
    pilot_and_ablations = run_all_experiments(out_dir=out_path.parent)

    bio_methods = bio_summary["methods"]
    # Explicit verifier ablation on real biological queries:
    # Compare 3_deterministic_core_only (no IndependentVerifier) vs 4_flywire_full_verified
    verifier_ablation = {
        "without_independent_verifier": {
            "biological_tasks": bio_methods["3_deterministic_core_only"]["biological_tasks"],
            "invalid_rejected": bio_methods["3_deterministic_core_only"]["invalid_queries_rejected"],
            "invalid_control_tasks": bio_methods["3_deterministic_core_only"]["invalid_control_tasks"],
            "edge_agreement": bio_methods["3_deterministic_core_only"]["exact_edge_count_agreement"],
            "provenance_completeness": bio_methods["3_deterministic_core_only"]["provenance_completeness_rate"],
            "bio_latency_p50_ms": bio_methods["3_deterministic_core_only"]["bio_latency_p50_ms"],
        },
        "with_independent_verifier": {
            "biological_tasks": bio_methods["4_flywire_full_verified"]["biological_tasks"],
            "invalid_rejected": bio_methods["4_flywire_full_verified"]["invalid_queries_rejected"],
            "invalid_control_tasks": bio_methods["4_flywire_full_verified"]["invalid_control_tasks"],
            "edge_agreement": bio_methods["4_flywire_full_verified"]["exact_edge_count_agreement"],
            "provenance_completeness": bio_methods["4_flywire_full_verified"]["provenance_completeness_rate"],
            "bio_latency_p50_ms": bio_methods["4_flywire_full_verified"]["bio_latency_p50_ms"],
        },
        "verifier_latency_overhead_ms": round(
            bio_methods["4_flywire_full_verified"]["bio_latency_p50_ms"]
            - bio_methods["3_deterministic_core_only"]["bio_latency_p50_ms"],
            2,
        ),
    }

    report = {
        "experiment": "Scientific Baseline Comparison and Ablations",
        "biological_benchmark_v783": {
            "data_origin": bio_summary["data_origin"],
            "cold_adapter_warmup_ms": bio_summary["cold_adapter_warmup_ms"],
            "methods_summary": {
                k: {mk: mv for mk, mv in v.items() if mk != "per_query"}
                for k, v in bio_methods.items()
            },
            "verifier_ablation_on_real_bio": verifier_ablation,
        },
        "controlled_synthetic_drift_and_ablations": pilot_and_ablations,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    res = run_phase29()
    print(json.dumps(res, indent=2))
