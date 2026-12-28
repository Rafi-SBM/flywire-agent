"""Unit tests for MorphologyQC stratified morphological anomaly detection."""

from __future__ import annotations

from flywire_agent.datasets.base import create_adapter
from flywire_agent.morphology.qc import MorphologyQC
from flywire_agent.schemas.common import DatasetId, DatasetMode, QCStatus, SnapshotContext
from flywire_agent.schemas.plan import EntityQuerySpec, QCConfig


def _ctx() -> SnapshotContext:
    return SnapshotContext(
        dataset=DatasetId.FAFB_FLYWIRE,
        mode=DatasetMode.SYNTHETIC_FIXTURE,
        materialization_version=783,
    )


def test_stratified_qc_preserves_compact_kenyon_cell_and_flags_anomalies() -> None:
    ctx = _ctx()
    adapter = create_adapter(ctx)
    qc = MorphologyQC(adapter)
    neurons = adapter.query_annotations(
        EntityQuerySpec(
            root_ids=[
                720575940990000005,  # valid compact Kenyon cell KCab-p
                720575940990000009,  # orphan fragment (3 components, no soma)
                720575940990000010,  # outlier_seg false merge (4 components, 10 stubs)
            ]
        ),
        ctx,
    )
    report = qc.assess_neurons(neurons, QCConfig(enabled=True, stratify_by="super_class"), ctx)
    by_id = {r.root_id: r for r in report.results}

    assert by_id[720575940990000005].qc_status == QCStatus.PASSED
    assert by_id[720575940990000009].qc_status == QCStatus.SUSPECTED_MORPHOLOGICAL_ANOMALY
    assert by_id[720575940990000010].qc_status == QCStatus.VERIFIED_SEGMENTATION_ISSUE
    assert by_id[720575940990000005].metrics.max_strahler_order >= 2
