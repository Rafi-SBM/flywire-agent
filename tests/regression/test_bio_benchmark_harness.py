"""Tests for the biological benchmark independent reference and real-data runner logic."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.feather as feather
from benchmarks.bio_queries import get_bio_benchmark_tasks
from benchmarks.bio_runner import run_bio_benchmark


def test_bio_benchmark_with_local_feather_fixture(tmp_path: Path) -> None:
    # Build a minimal valid feather + annotations + proofread_root_ids_783.npy in tmp_path
    # to test IndependentBioReference and all 5 the biological benchmark runners offline without
    # fabricating biological findings (strictly testing harness wiring & metrics).
    tasks = get_bio_benchmark_tasks(tmp_path)
    assert len(tasks) == 18

    all_ids = sorted(
        {rid for t in tasks if not t.expects_rejection for rid in t.plan.entities.root_ids}
        | {720575940622838154, 720575940600000099}
    )
    np.save(tmp_path / "proofread_root_ids_783.npy", np.array(all_ids, dtype=np.int64))

    ann_rows = ["supervoxel_id\troot_id\tcell_type\tsuper_class\ttop_nt\ttop_nt_conf"]
    for idx, rid in enumerate(all_ids):
        ann_rows.append(f"{idx+1}\t{rid}\tType{idx}\tcentral\tacetylcholine\t0.85")
    (tmp_path / "Supplemental_file1_neuron_annotations.tsv").write_text(
        "\n".join(ann_rows) + "\n", encoding="utf-8"
    )

    edge_rows = []
    for t in tasks:
        if t.expects_rejection:
            continue
        for rid in t.plan.entities.root_ids[:2]:
            if t.plan.traversal.mode == "upstream":
                edge_rows.append({"pre_pt_root_id": 720575940600000099, "post_pt_root_id": rid, "neuropil": "GNG", "syn_count": 15, "nt_type": "acetylcholine"})
            else:
                edge_rows.append({"pre_pt_root_id": rid, "post_pt_root_id": 720575940622838154, "neuropil": "PLP_L", "syn_count": 18, "nt_type": "acetylcholine"})
    tbl = pa.Table.from_pylist(edge_rows)
    feather.write_feather(tbl, tmp_path / "proofread_connections_783.feather")

    summary = run_bio_benchmark(data_dir=tmp_path, out_dir=tmp_path / "bio_out")
    full = summary["methods"]["4_flywire_full_verified"]
    fafbseg_style = summary["methods"]["2_fafbseg_style_script"]

    assert full["tasks_evaluated"] == 18
    assert full["invalid_queries_rejected"] == 2
    assert full["false_success_count"] == 0
    assert full["exact_edge_count_agreement"] == 1.0
    assert full["missing_edges_total"] == 0
    assert full["extra_edges_total"] == 0
    assert fafbseg_style["false_success_count"] >= 1
