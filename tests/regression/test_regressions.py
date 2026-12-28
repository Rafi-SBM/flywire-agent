"""Regression tests for dataset and multimodal QC bug fixes."""

from __future__ import annotations

from pathlib import Path

from flywire_agent.datasets.fafb_static import StaticFlyWireAdapter
from flywire_agent.morphology.multimodal_qc import (
    MultimodalNeuronQC,
    compute_wilson_ci,
    extract_skeleton_features,
)
from flywire_agent.schemas.common import DatasetId, DatasetMode, SnapshotContext


def test_static_adapter_limit_keeps_highest_synapse_pairs(tmp_path: Path) -> None:
    """Verify query_edges(limit=2) keeps highest-synapse pairs regardless of numeric root_id order."""
    (tmp_path / "Supplemental_file1_neuron_annotations.tsv").write_text(
        "supervoxel_id\troot_id\tcell_type\tsuper_class\ttop_nt\ttop_nt_conf\n"
        "1\t720575940600000001\tSeed\tcentral\tacetylcholine\t0.9\n",
        encoding="utf-8",
    )
    (tmp_path / "connections.csv").write_text(
        "pre_pt_root_id,post_pt_root_id,neuropil,syn_count\n"
        "720575940600000001,720575940600000002,EB,5\n"
        "720575940600000001,720575940600000003,EB,8\n"
        "720575940600000001,720575940699999999,EB,50\n",
        encoding="utf-8",
    )
    ctx = SnapshotContext(
        dataset=DatasetId.FAFB_FLYWIRE,
        mode=DatasetMode.STATIC_RELEASE,
        materialization_version=783,
        archive_path=str(tmp_path),
    )
    adapter = StaticFlyWireAdapter(ctx, data_dir=tmp_path)
    rows, complete = adapter.query_edges([720575940600000001], direction="downstream", context=ctx, min_synapses=1, limit=2)
    assert complete is False
    kept_posts = {int(r["post_root_id"]) for r in rows}
    assert kept_posts == {720575940699999999, 720575940600000003}


def test_multimodal_qc_abstention_and_no_status_leakage() -> None:
    """Verify MultimodalNeuronQC ignores outlier_seg when use_proofreading_metadata=False and abstains cleanly."""
    # Simple intact single-component tree (5 nodes in nm)
    nodes = [
        {"node_id": 1, "parent_id": -1, "x": 0.0, "y": 0.0, "z": 0.0, "radius": 100.0},
        {"node_id": 2, "parent_id": 1, "x": 2000.0, "y": 0.0, "z": 0.0, "radius": 90.0},
        {"node_id": 3, "parent_id": 2, "x": 4000.0, "y": 0.0, "z": 0.0, "radius": 85.0},
        {"node_id": 4, "parent_id": 3, "x": 6000.0, "y": 0.0, "z": 0.0, "radius": 80.0},
        {"node_id": 5, "parent_id": 4, "x": 8000.0, "y": 0.0, "z": 0.0, "radius": 75.0},
    ]
    feats = extract_skeleton_features(nodes, healed_nodes=nodes, soma_xyz_nm=(0.0, 0.0, 0.0))
    assert feats["raw_components"] == 1
    assert feats["healed_components"] == 1
    assert feats["soma_in_largest_component"] is True

    blind = MultimodalNeuronQC(use_proofreading_metadata=False)
    res_blind = blind.assess(
        root_id=720575940600000010,
        features=feats,
        super_class="central",
        has_soma_annotation=True,
        proofreading_status="outlier_seg",
    )
    assert res_blind.modalities["proofreading_metadata"].available is False
    assert res_blind.decision == "no_anomaly_detected"

    # Missing skeleton triggers explicit abstention
    res_empty = blind.assess(root_id=720575940600000011, features={"node_count": 0})
    assert res_empty.abstained is True
    assert res_empty.decision == "uncertain_abstain"

    lo, hi = compute_wilson_ci(10, 25)
    assert 0.2 <= lo < hi <= 0.65
