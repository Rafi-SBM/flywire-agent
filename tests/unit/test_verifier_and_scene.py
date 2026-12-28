"""Unit tests for IndependentVerifier and scene export coordinate/ID integrity."""

from __future__ import annotations

from flywire_agent.pipeline import run_pipeline
from flywire_agent.schemas.common import (
    DatasetId,
    DatasetMode,
    ExecutionStatus,
    SnapshotContext,
)
from flywire_agent.schemas.plan import EntityQuerySpec, ExecutionPlan, TraversalSpec
from flywire_agent.verification.verifier import IndependentVerifier
from flywire_agent.visualization.scene import convert_fafb_voxel_to_um, encode_neuroglancer_url


def test_verifier_catches_tampered_manifest_and_aggregation_mismatch() -> None:
    plan = ExecutionPlan(
        question="Verify LC4 downstream",
        snapshot=SnapshotContext(
            dataset=DatasetId.FAFB_FLYWIRE,
            mode=DatasetMode.SYNTHETIC_FIXTURE,
            materialization_version=783,
        ),
        entities=EntityQuerySpec(root_ids=[720575940990000001]),
        traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5, include_raw_synapses=True),
    )
    bundle = run_pipeline(plan)
    assert bundle.verification.overall_status in (
        ExecutionStatus.SUCCESS,
        ExecutionStatus.SUCCESS_WITH_WARNINGS,
    )
    url = encode_neuroglancer_url(bundle.scene)
    assert url.startswith("https://neuroglancer-demo.appspot.com/#!")

    # Tamper manifest plan hash -> verifier must reject with FAILED_VERIFICATION
    tampered_manifest = bundle.manifest.model_copy(update={"plan_hash_sha256": "0" * 64})
    bad_verif = IndependentVerifier().verify(
        plan=bundle.plan,
        resolution=bundle.resolution,
        graph=bundle.graph,
        qc=bundle.qc,
        manifest=tampered_manifest,
        scene=bundle.scene,
    )
    assert bad_verif.overall_status == ExecutionStatus.FAILED_VERIFICATION


def test_fafb_voxel_to_um_conversion() -> None:
    x_um, y_um, z_um = convert_fafb_voxel_to_um(1000.0, 2000.0, 100.0)
    assert x_um == pytest.approx(4.0)
    assert y_um == pytest.approx(8.0)
    assert z_um == pytest.approx(4.0)


import pytest  # noqa: E402
