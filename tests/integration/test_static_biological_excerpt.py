"""Integration test against real verified biological FlyWire v783 annotation excerpt."""

from __future__ import annotations

from pathlib import Path

from flywire_agent.pipeline import run_pipeline
from flywire_agent.schemas.common import DatasetId, DatasetMode, ExecutionStatus, SnapshotContext
from flywire_agent.schemas.plan import EntityQuerySpec, ExecutionPlan, TraversalSpec

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "v783_biological_excerpt"


def test_static_biological_v783_excerpt_resolution_and_manifest(tmp_path: Path) -> None:
    plan = ExecutionPlan(
        question="Verify biological v783 LC4, LPLC2, KCab-p, and EPG annotations",
        snapshot=SnapshotContext(
            dataset=DatasetId.FAFB_FLYWIRE,
            mode=DatasetMode.STATIC_RELEASE,
            materialization_version=783,
            release_tag="v783-biological-excerpt",
            archive_path=str(FIXTURE_DIR),
        ),
        entities=EntityQuerySpec(
            root_ids=[
                720575940618002644,
                720575940626745392,
                720575940627048522,
                720575940614297640,
            ]
        ),
        traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5),
    )
    bundle = run_pipeline(plan, static_dir=FIXTURE_DIR, out_dir=tmp_path / "bio_v783")
    assert len(bundle.resolution.entities) == 4
    by_id = {e.resolved_root_id: e for e in bundle.resolution.entities}
    assert by_id[720575940618002644].cell_type == "LC4"
    assert by_id[720575940626745392].cell_type == "LPLC2"
    assert by_id[720575940627048522].cell_type == "KCab-p"
    assert by_id[720575940614297640].cell_type == "EPG"
    assert bundle.verification.overall_status in (
        ExecutionStatus.SUCCESS,
        ExecutionStatus.SUCCESS_WITH_WARNINGS,
    )
