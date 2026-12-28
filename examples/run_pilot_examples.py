"""Working offline examples for flywire-agent using synthetic drift and biological v783 excerpt."""

from __future__ import annotations

from pathlib import Path

from flywire_agent.pipeline import run_pipeline
from flywire_agent.schemas.common import DatasetId, DatasetMode, SnapshotContext
from flywire_agent.schemas.plan import EntityQuerySpec, ExecutionPlan, TraversalSpec


def main() -> None:
    # 1. Synthetic LC4 -> DNp01 Giant Fiber circuit example
    syn_plan = ExecutionPlan(
        question="Trace downstream escape circuit from LC4 (synthetic fixture)",
        snapshot=SnapshotContext(
            dataset=DatasetId.FAFB_FLYWIRE,
            mode=DatasetMode.SYNTHETIC_FIXTURE,
            materialization_version=783,
        ),
        entities=EntityQuerySpec(root_ids=[720575940990000001]),
        traversal=TraversalSpec(mode="downstream", hops=2, min_synapses=5),
    )
    b1 = run_pipeline(syn_plan, out_dir=Path("artifacts/example_synthetic_lc4"))
    print("Synthetic LC4 status:", b1.verification.overall_status.value, "edges:", len(b1.graph.edges))

    # 2. Real biological v783 annotation excerpt verification
    bio_dir = Path("tests/fixtures/v783_biological_excerpt")
    bio_plan = ExecutionPlan(
        question="Verify biological v783 LC4 and EPG annotations",
        snapshot=SnapshotContext(
            dataset=DatasetId.FAFB_FLYWIRE,
            mode=DatasetMode.STATIC_RELEASE,
            materialization_version=783,
            archive_path=str(bio_dir),
        ),
        entities=EntityQuerySpec(root_ids=[720575940618002644, 720575940614297640]),
        traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5),
    )
    b2 = run_pipeline(bio_plan, static_dir=bio_dir, out_dir=Path("artifacts/example_bio_v783"))
    print("Biological v783 excerpt status:", b2.verification.overall_status.value)


if __name__ == "__main__":
    main()
