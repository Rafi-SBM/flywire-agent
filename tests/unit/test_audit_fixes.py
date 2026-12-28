"""Regression tests verifying every audit fix."""

from __future__ import annotations

from pathlib import Path

import pytest

from flywire_agent.datasets.base import create_adapter
from flywire_agent.datasets.errors import SchemaValidationError
from flywire_agent.morphology.qc import MorphologyQC
from flywire_agent.orchestration.graph import parse_llm_plan_json
from flywire_agent.pipeline import run_pipeline
from flywire_agent.schemas.common import DatasetId, DatasetMode, ExecutionStatus, SnapshotContext
from flywire_agent.schemas.plan import EntityQuerySpec, ExecutionPlan, QCConfig, TraversalSpec
from flywire_agent.verification.verifier import IndependentVerifier


def test_static_adapter_refuses_silent_cleft_filter_drop() -> None:
    bio_dir = Path(__file__).resolve().parents[1] / "fixtures" / "v783_biological_excerpt"
    ctx = SnapshotContext(
        dataset=DatasetId.FAFB_FLYWIRE,
        mode=DatasetMode.STATIC_RELEASE,
        materialization_version=783,
        archive_path=str(bio_dir),
    )
    adapter = create_adapter(ctx, static_dir=bio_dir)
    assert adapter.active_capabilities()["cleft_scores"] is False
    with pytest.raises(SchemaValidationError, match="cleft_score"):
        adapter.query_edges(
            [720575940618002644],
            direction="downstream",
            context=ctx,
            min_cleft_score=50.0,
        )


def test_qc_does_not_fabricate_zscore_when_n_is_zero() -> None:
    bio_dir = Path(__file__).resolve().parents[1] / "fixtures" / "v783_biological_excerpt"
    ctx = SnapshotContext(
        dataset=DatasetId.FAFB_FLYWIRE,
        mode=DatasetMode.STATIC_RELEASE,
        materialization_version=783,
        archive_path=str(bio_dir),
    )
    adapter = create_adapter(ctx, static_dir=bio_dir)
    qc = MorphologyQC(adapter)
    res = qc.assess_single(
        root_id=720575940618002644,
        cell_type="LC4",
        super_class="visual_projection",
        annotation_status=None,
        config=QCConfig(enabled=True, stratify_by="super_class"),
        context=ctx,
    )
    assert res.metrics.reference_sample_size == 0
    assert res.metrics.cable_length_z_score is None


def test_verifier_flags_truncation_by_max_edges_as_partial() -> None:
    plan = ExecutionPlan(
        question="Verify truncation status",
        snapshot=SnapshotContext(
            dataset=DatasetId.FAFB_FLYWIRE,
            mode=DatasetMode.SYNTHETIC_FIXTURE,
            materialization_version=783,
        ),
        entities=EntityQuerySpec(root_ids=[720575940990000001]),
        traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=1, max_edges=1),
    )
    bundle = run_pipeline(plan)
    assert bundle.graph.completeness.pagination_complete is False
    assert bundle.verification.overall_status == ExecutionStatus.PARTIAL

    plan_nodes = plan.model_copy(
        update={"traversal": TraversalSpec(mode="downstream", hops=1, min_synapses=1, max_nodes=2)}
    )
    bundle_nodes = run_pipeline(plan_nodes)
    assert bundle_nodes.graph.completeness.truncated_by_max_nodes is True
    assert bundle_nodes.verification.overall_status == ExecutionStatus.PARTIAL


def test_verifier_catches_cleft_and_neuropil_filter_violations() -> None:
    plan = ExecutionPlan(
        question="Check filter invariants",
        snapshot=SnapshotContext(
            dataset=DatasetId.FAFB_FLYWIRE,
            mode=DatasetMode.SYNTHETIC_FIXTURE,
            materialization_version=783,
        ),
        entities=EntityQuerySpec(root_ids=[720575940990000001]),
        traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5),
    )
    bundle = run_pipeline(plan)
    # Ask verifier with stricter plan that returned edges violate
    strict_plan = plan.model_copy(
        update={
            "traversal": TraversalSpec(
                mode="downstream", hops=1, min_synapses=5, min_cleft_score=999.0
            )
        }
    )
    verif = IndependentVerifier().verify(
        plan=strict_plan,
        resolution=bundle.resolution,
        graph=bundle.graph,
        qc=bundle.qc,
        manifest=bundle.manifest,
        scene=bundle.scene,
    )
    assert verif.overall_status == ExecutionStatus.FAILED_VERIFICATION


def test_synthetic_scene_does_not_claim_real_gcs_segmentation() -> None:
    plan = ExecutionPlan(
        question="Scene source separation",
        snapshot=SnapshotContext(
            dataset=DatasetId.FAFB_FLYWIRE,
            mode=DatasetMode.SYNTHETIC_FIXTURE,
            materialization_version=783,
        ),
        entities=EntityQuerySpec(root_ids=[720575940990000001]),
    )
    bundle = run_pipeline(plan)
    seg_layers = [lyr for lyr in bundle.scene["layers"] if lyr["type"] == "segmentation"]
    assert all(str(lyr["source"]).startswith("synthetic://") for lyr in seg_layers)


def test_llm_plan_cannot_inject_target_snapshot() -> None:
    bad_json = (
        '{"question":"x","snapshot":{"dataset":"fafb_flywire","mode":"synthetic_fixture",'
        '"materialization_version":783},"target_snapshot":{"dataset":"fafb_flywire",'
        '"mode":"synthetic_fixture","materialization_version":810},"entities":{"root_ids":["720575940990000001"]}}'
    )
    with pytest.raises(ValueError, match="target_snapshot"):
        parse_llm_plan_json(
            bad_json,
            expected_snapshot=SnapshotContext(
                dataset=DatasetId.FAFB_FLYWIRE,
                mode=DatasetMode.SYNTHETIC_FIXTURE,
                materialization_version=783,
            ),
        )
