"""Expand the verified FlyWire v783 skeleton sample to 160 neurons (cal=80, held_out=80).

Source: https://storage.googleapis.com/flywire_v141_m783 (skeletons_mip_1, nm coordinates)
paired with pinned flyconnectome/flywire_annotations@v2.1.0 (Supplemental_file1_neuron_annotations.tsv).
Retains the existing 40 calibration skeletons inside the calibration split so held-out
evaluation neurons are 100% disjoint and never inspected during threshold calibration.
"""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from cloudvolume import CloudVolume
from scripts.fetch_v783_skeleton_subset import GCS_V783_SOURCE, skeleton_to_swc_text


def build_stratified_plan(data_dir: Path, seed: int = 20261221) -> list[dict[str, Any]]:
    """Build deterministic 160-neuron cal (80) + held_out (80) stratified plan."""
    ann_path = data_dir / "Supplemental_file1_neuron_annotations.tsv"
    df = pd.read_csv(ann_path, sep="\t", low_memory=False)
    existing_manifest_path = data_dir / "skeleton_subset_manifest.json"
    existing_neurons: list[dict[str, Any]] = []
    if existing_manifest_path.exists():
        existing_neurons = json.loads(existing_manifest_path.read_text(encoding="utf-8"))["neurons"]

    rng = np.random.default_rng(seed)
    plan: list[dict[str, Any]] = []
    seen: set[int] = set()

    for item in existing_neurons:
        rid = int(item["root_id"])
        if rid not in seen:
            seen.add(rid)
            plan.append({**item, "split": "calibration"})

    def _row_to_item(row: pd.Series, group: str, split: str) -> dict[str, Any]:
        return {
            "root_id": int(row["root_id"]),
            "group": group,
            "split": split,
            "cell_type": None if pd.isna(row.get("cell_type")) else str(row["cell_type"]),
            "hemibrain_type": None if pd.isna(row.get("hemibrain_type")) else str(row["hemibrain_type"]),
            "super_class": None if pd.isna(row.get("super_class")) else str(row["super_class"]),
            "status": None if pd.isna(row.get("status")) else str(row["status"]),
            "has_soma_x": not pd.isna(row.get("soma_x")),
        }

    def _sample_add(sub: pd.DataFrame, group: str, split: str, n_needed: int) -> None:
        if n_needed <= 0:
            return
        pool = sub[~sub["root_id"].isin(seen)]
        if pool.empty:
            return
        idxs = rng.permutation(len(pool))[:n_needed]
        for idx in idxs:
            row = pool.iloc[int(idx)]
            rid = int(row["root_id"])
            seen.add(rid)
            plan.append(_row_to_item(row, group, split))

    normal = df[df["status"].isna() & df["soma_x"].notna()]
    std_pool = normal[normal["super_class"].isin(["central", "visual_projection", "descending", "sensory"])]
    compact_pool = normal[
        normal["cell_type"].isin(["T4a", "Dm3", "KCab-p", "KCab"])
        | normal["hemibrain_type"].isin(["KCab-p", "T4a"])
    ]
    seg_pool = df[df["status"] == "outlier_seg"]
    bio_pool = df[df["status"] == "outlier_bio"]

    # Bring calibration split from 40 -> 80 (25 std, 10 compact, 25 seg, 20 bio)
    cal_counts = {
        "proofread_standard": sum(1 for x in plan if x["split"] == "calibration" and x["group"] == "proofread_standard"),
        "compact_valid": sum(1 for x in plan if x["split"] == "calibration" and x["group"] == "compact_valid"),
        "biological_outlier_seg": sum(1 for x in plan if x["split"] == "calibration" and x["group"] == "biological_outlier_seg"),
        "biological_outlier_bio": sum(1 for x in plan if x["split"] == "calibration" and x["group"] == "biological_outlier_bio"),
    }
    _sample_add(std_pool, "proofread_standard", "calibration", 25 - cal_counts["proofread_standard"])
    _sample_add(compact_pool, "compact_valid", "calibration", 10 - cal_counts["compact_valid"])
    _sample_add(seg_pool, "biological_outlier_seg", "calibration", 25 - cal_counts["biological_outlier_seg"])
    _sample_add(bio_pool, "biological_outlier_bio", "calibration", 20 - cal_counts["biological_outlier_bio"])

    # Completely disjoint held_out split (n=80: 25 std, 10 compact, 25 seg, 20 bio)
    _sample_add(std_pool, "proofread_standard", "held_out", 25)
    _sample_add(compact_pool, "compact_valid", "held_out", 10)
    _sample_add(seg_pool, "biological_outlier_seg", "held_out", 25)
    _sample_add(bio_pool, "biological_outlier_bio", "held_out", 20)

    return plan


def main(data_dir: Path = Path("data/flywire_v783"), min_free_gb: float = 5.0) -> None:
    free_gb = shutil.disk_usage(data_dir).free / (1024**3)
    if free_gb < min_free_gb:
        raise RuntimeError(f"Insufficient disk space ({free_gb:.2f} GiB < {min_free_gb} GiB).")

    skel_dir = data_dir / "skeletons"
    skel_dir.mkdir(parents=True, exist_ok=True)
    plan = build_stratified_plan(data_dir)
    cv = CloudVolume(GCS_V783_SOURCE, use_https=True, progress=False)

    completed: list[dict[str, Any]] = []
    for item in plan:
        rid = int(item["root_id"])
        swc_path = skel_dir / f"{rid}.swc"
        if not swc_path.exists():
            sk = cv.skeleton.get(rid)
            swc_path.write_text(skeleton_to_swc_text(sk, rid), encoding="utf-8")
        completed.append({**item, "swc_file": str(swc_path)})

    out_manifest = {
        "source": GCS_V783_SOURCE,
        "materialization_version": 783,
        "data_origin": "biological_flywire_v783_skeletons",
        "annotations_tag": "flyconnectome/flywire_annotations@v2.1.0",
        "fetched_utc": datetime.now(UTC).isoformat(),
        "total_count": len(completed),
        "calibration_count": sum(1 for x in completed if x["split"] == "calibration"),
        "held_out_count": sum(1 for x in completed if x["split"] == "held_out"),
        "neurons": completed,
    }
    (data_dir / "skeleton_eval_manifest.json").write_text(
        json.dumps(out_manifest, indent=2), encoding="utf-8"
    )
    print(
        f"Prepared {len(completed)} skeletons (cal={out_manifest['calibration_count']}, "
        f"held_out={out_manifest['held_out_count']})"
    )


if __name__ == "__main__":
    main()
