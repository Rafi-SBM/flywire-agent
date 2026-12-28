"""Independent, leakage-free morphological & multimodal QC validation.

Strictly separates:
- Calibration split (n=80) vs. completely disjoint Held-out evaluation split (n=80)
- Raw vs. healed (1 um and 5 um) skeletons
- Blind feature detectors (target status withheld) vs. metadata-assisted reference
- Real biological evaluation vs. controlled synthetic perturbation robustness
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from experiments.run_real_morphology_qc import InMemorySkeletonAdapter, _load_swc_nodes

from flywire_agent.datasets.base import SkeletonData
from flywire_agent.morphology.multimodal_qc import (
    MultimodalNeuronQC,
    compute_wilson_ci,
    extract_skeleton_features,
    heal_skeleton_fast,
)
from flywire_agent.morphology.qc import MorphologyQC
from flywire_agent.schemas.common import DatasetId, DatasetMode, QCStatus, SnapshotContext
from flywire_agent.schemas.plan import QCConfig


def _binary_metrics(
    records: list[dict[str, Any]],
    pred_key: str,
    *,
    treat_abstain_as_negative: bool = True,
) -> dict[str, Any]:
    tp = fp = fn = tn = abstained = 0
    for r in records:
        truth = bool(r["is_outlier_seg"])
        pred_raw = r[pred_key]
        if pred_raw == "abstain":
            abstained += 1
            pred = not treat_abstain_as_negative
        else:
            pred = bool(pred_raw)
        if pred and truth:
            tp += 1
        elif pred and not truth:
            fp += 1
        elif not pred and truth:
            fn += 1
        else:
            tn += 1

    n = len(records)
    evaluated = n
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
    return {
        "n": evaluated,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "abstained": abstained,
        "abstention_rate": round(abstained / n, 4) if n else 0.0,
        "precision": round(prec, 4),
        "precision_ci95": list(compute_wilson_ci(tp, tp + fp)),
        "recall": round(rec, 4),
        "recall_ci95": list(compute_wilson_ci(tp, tp + fn)),
        "false_positive_rate": round(fpr, 4),
        "fpr_ci95": list(compute_wilson_ci(fp, fp + tn)),
        "f1": round(f1, 4),
    }


def _subgroup_breakdown(
    records: list[dict[str, Any]],
    key_fn: Any,
    pred_key: str,
) -> dict[str, Any]:
    buckets: dict[str, list[dict[str, Any]]] = {}
    for r in records:
        buckets.setdefault(str(key_fn(r)), []).append(r)
    return {k: _binary_metrics(v, pred_key) for k, v in sorted(buckets.items())}


def _calibrate_simple_thresholds(cal_records: list[dict[str, Any]]) -> dict[str, float]:
    """Derive interpretable topology/geometry thresholds strictly from calibration valid neurons."""
    cal_valid = [r for r in cal_records if not r["is_outlier_seg"] and r["group"] != "biological_outlier_bio"]
    hp_vals = [float(r["feat_5um"]["hairpin_fraction"]) for r in cal_valid]
    tr_vals = [float(r["feat_5um"]["thin_radius_fraction"]) for r in cal_valid]
    lfrac_vals = [float(r["feat_5um"]["largest_component_fraction"]) for r in cal_valid]
    br_sums = [float(r["feat_5um"]["sum_bridged_gap_um"]) for r in cal_valid]
    return {
        "max_hairpin_99p": round(float(np.percentile(hp_vals, 99)), 4),
        "max_thin_radius_99p": round(float(np.percentile(tr_vals, 99)), 4),
        "min_largest_comp_frac_1p": round(float(np.percentile(lfrac_vals, 1)), 4),
        "max_bridged_gap_sum_99p": round(float(np.percentile(br_sums, 99)), 2),
    }


def run_phase26_27(
    data_dir: Path = Path("data/flywire_v783"),
    out_path: Path = Path("experiments/results/morphology_validation.json"),
) -> dict[str, Any]:
    t0 = time.perf_counter()
    manifest_path = data_dir / "skeleton_eval_manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Missing {manifest_path}. Run scripts/expand_v783_skeleton_eval.py first.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    ann_df = pd.read_csv(data_dir / "Supplemental_file1_neuron_annotations.tsv", sep="\t", low_memory=False)
    ann_df = ann_df.set_index("root_id")

    # Optional real degree consistency if proofread_connections_783.feather is verified & present
    conn_deg: dict[int, int] | None = None
    conn_path = data_dir / "proofread_connections_783.feather"
    if conn_path.exists():
        import pyarrow.feather as feather

        tbl = feather.read_table(conn_path, columns=["pre_pt_root_id", "post_pt_root_id", "syn_count"], memory_map=True)
        cdf = tbl.to_pandas()
        pre_s = cdf.groupby("pre_pt_root_id")["syn_count"].sum()
        post_s = cdf.groupby("post_pt_root_id")["syn_count"].sum()
        all_rids = set(pre_s.index) | set(post_s.index)
        conn_deg = {int(r): int(pre_s.get(r, 0)) + int(post_s.get(r, 0)) for r in all_rids}

    ctx = SnapshotContext(
        dataset=DatasetId.FAFB_FLYWIRE,
        mode=DatasetMode.STATIC_RELEASE,
        materialization_version=783,
        archive_path=str(data_dir),
    )

    records: list[dict[str, Any]] = []
    healed_cache_5um: dict[int, list[dict[str, Any]]] = {}
    feat_cache_path = data_dir / "skeleton_features_cache_v2.json"
    feat_cache: dict[str, Any] = {}
    if feat_cache_path.exists():
        feat_cache = json.loads(feat_cache_path.read_text(encoding="utf-8"))
    cache_dirty = False

    for item in manifest["neurons"]:
        rid = int(item["root_id"])
        rid_str = str(rid)
        if rid_str in feat_cache:
            cached_entry = feat_cache[rid_str]
            feat_raw = cached_entry["feat_raw"]
            feat_1um = cached_entry["feat_1um"]
            feat_5um = cached_entry["feat_5um"]
            raw_nodes = _load_swc_nodes(Path(item["swc_file"]))
            healed_cache_5um[rid] = heal_skeleton_fast(raw_nodes, rid, max_dist_um=5.0)
        else:
            raw_nodes = _load_swc_nodes(Path(item["swc_file"]))
            healed_1um = heal_skeleton_fast(raw_nodes, rid, max_dist_um=1.0)
            healed_5um = heal_skeleton_fast(raw_nodes, rid, max_dist_um=5.0)
            healed_cache_5um[rid] = healed_5um

            row = ann_df.loc[rid] if rid in ann_df.index else None
            soma_xyz: tuple[float, float, float] | None = None
            if (
                row is not None
                and not isinstance(row, pd.DataFrame)
                and not pd.isna(row.get("soma_x"))
                and not pd.isna(row.get("soma_y"))
                and not pd.isna(row.get("soma_z"))
            ):
                # Annotation soma_x/y/z are in FAFB14.1 (4, 4, 40) nm voxels; convert cleanly to nm.
                    soma_xyz = (
                        float(row["soma_x"]) * 4.0,
                        float(row["soma_y"]) * 4.0,
                        float(row["soma_z"]) * 40.0,
                    )

            feat_raw = extract_skeleton_features(raw_nodes, healed_nodes=None, soma_xyz_nm=soma_xyz)
            feat_1um = extract_skeleton_features(raw_nodes, healed_nodes=healed_1um, soma_xyz_nm=soma_xyz)
            feat_5um = extract_skeleton_features(raw_nodes, healed_nodes=healed_5um, soma_xyz_nm=soma_xyz)

            feat_healed_only = extract_skeleton_features(healed_5um, healed_nodes=healed_5um, soma_xyz_nm=soma_xyz)
            feat_5um["healed_only_cable_um"] = feat_healed_only["raw_cable_um"]
            feat_5um["healed_only_hairpin_fraction"] = feat_healed_only["hairpin_fraction"]
            feat_5um["healed_only_short_terminal_fraction"] = feat_healed_only["short_terminal_fraction"]
            feat_cache[rid_str] = {
                "feat_raw": feat_raw,
                "feat_1um": feat_1um,
                "feat_5um": feat_5um,
            }
            cache_dirty = True

        row = ann_df.loc[rid] if rid in ann_df.index else None
        top_nt_conf: float | None = None
        if row is not None and not isinstance(row, pd.DataFrame) and not pd.isna(row.get("top_nt_conf")):
            top_nt_conf = float(row["top_nt_conf"])

        records.append(
            {
                "root_id": rid,
                "split": item["split"],
                "group": item["group"],
                "super_class": item["super_class"],
                "cell_type": item["cell_type"] or item["hemibrain_type"],
                "status_label": item["status"],
                "is_outlier_seg": item["status"] == "outlier_seg",
                "has_soma_x": bool(item["has_soma_x"]),
                "top_nt_conf": top_nt_conf,
                "total_chemical_synapses": conn_deg.get(rid) if conn_deg is not None else None,
                "feat_raw": feat_raw,
                "feat_1um": feat_1um,
                "feat_5um": feat_5um,
            }
        )

    cal_records = [r for r in records if r["split"] == "calibration"]
    eval_records = [r for r in records if r["split"] == "held_out"]

    # Calibration-only empirical priors (NEVER touch eval_records!)
    cal_valid = [r for r in cal_records if r["group"] in ("proofread_standard", "compact_valid")]
    cal_thresholds = _calibrate_simple_thresholds(cal_records)

    mm_fit_input = [
        {
            "super_class": r["super_class"],
            "cell_type": r["cell_type"],
            "hemibrain_type": r["cell_type"],
            "features": r["feat_5um"],
        }
        for r in cal_valid
    ]
    mm_blind = MultimodalNeuronQC.fit_from_calibration_valid(mm_fit_input, use_proofreading_metadata=False)
    mm_meta = MultimodalNeuronQC.fit_from_calibration_valid(mm_fit_input, use_proofreading_metadata=True)

    # Frozen hand-rule MorphologyQC baseline (no status leakage)
    frozen_adapter = InMemorySkeletonAdapter(ctx, data_dir=data_dir)
    for rid, hnodes in healed_cache_5um.items():
        r_rec = next(x for x in records if x["root_id"] == rid)
        frozen_adapter.override_skeletons[rid] = SkeletonData(
            root_id=rid,
            nodes=hnodes,
            coordinate_units="nm",
            has_soma=r_rec["has_soma_x"],
            proofreading_status=None,
        )
    # Provide calibration super_class cable stats ONLY (never held-out stats)
    for sc, st in mm_blind.super_class_stats.items():
        frozen_adapter.override_stats[sc] = {"mean_cable_um": st["mean"], "std_cable_um": st["std"], "n": int(st["n"])}
    frozen_qc = MorphologyQC(frozen_adapter)
    frozen_cfg = QCConfig(
        enabled=True,
        stratify_by="super_class",
        max_connected_components=2,
        max_suspicious_terminal_fraction=0.75,
    )

    # Assign size quartiles strictly based on calibration boundaries
    cal_cables = [float(r["feat_5um"]["healed_cable_um"]) for r in cal_records]
    q_bounds = [float(np.percentile(cal_cables, q)) for q in (25, 50, 75)]

    def _size_bin(cable: float) -> str:
        if cable <= q_bounds[0]:
            return f"Q1_<=_{q_bounds[0]:.0f}um"
        if cable <= q_bounds[1]:
            return f"Q2_{q_bounds[0]:.0f}_{q_bounds[1]:.0f}um"
        if cable <= q_bounds[2]:
            return f"Q3_{q_bounds[1]:.0f}_{q_bounds[2]:.0f}um"
        return f"Q4_>_{q_bounds[2]:.0f}um"

    # Evaluate all methods cleanly across cal and held_out WITHOUT leaking status
    for r in records:
        rid = r["root_id"]
        f_raw = r["feat_raw"]
        f_1 = r["feat_1um"]
        f_5 = r["feat_5um"]
        r["size_quartile"] = _size_bin(float(f_5["healed_cable_um"]))

        # 0. Frozen hand-rule MorphologyQC baseline (topology + super_class z without status)
        res_frozen = frozen_qc.assess_single(
            root_id=rid,
            cell_type=r["cell_type"],
            super_class=r["super_class"],
            annotation_status=None,
            config=frozen_cfg,
            context=ctx,
        )
        r["pred_0_frozen_phase19"] = res_frozen.qc_status != QCStatus.PASSED

        # Healing masking flags under uncalibrated vs healed thresholds
        r["pred_raw_unhealed_comp_gt2"] = f_raw["raw_components"] > 2
        r["pred_healed_1um_comp_gt2"] = f_1["healed_components"] > 2
        r["pred_healed_5um_comp_gt2"] = f_5["healed_components"] > 2

        # 1. Non-target metadata-only (missing cell_type in central/vp or missing soma in central or low NT conf)
        r["pred_1_metadata_nontarget_only"] = bool(
            (r["cell_type"] is None and r["super_class"] in ("central", "visual_projection"))
            or (not r["has_soma_x"] and r["super_class"] == "central")
            or (r["top_nt_conf"] is not None and r["top_nt_conf"] < 0.40)
        )

        # 2. Topology-only (cal-derived thresholds on components, largest_comp_frac, bridged gaps, terminals)
        r["pred_2_topology_only"] = bool(
            f_5["healed_components"] > 2
            or f_5["largest_component_fraction"] < cal_thresholds["min_largest_comp_frac_1p"]
            or f_5["sum_bridged_gap_um"] > cal_thresholds["max_bridged_gap_sum_99p"]
            or f_5["healed_only_short_terminal_fraction"] > 0.75
        )

        # 3. Geometry-only (cal-derived hairpin/radius/cable thresholds)
        sc_ref = mm_blind.super_class_stats.get(r["super_class"] or "")
        z_sc = (float(f_5["healed_cable_um"]) - sc_ref["mean"]) / sc_ref["std"] if sc_ref else 0.0
        r["pred_3_geometry_only"] = bool(
            f_5["hairpin_fraction"] > cal_thresholds["max_hairpin_99p"]
            or f_5["thin_radius_fraction"] > cal_thresholds["max_thin_radius_99p"]
            or f_5["max_seg_um"] > 5.0
            or z_sc < -2.2
            or z_sc > 3.0
        )

        # 4. Blind multimodal interpretable detector (supports abstain)
        mm_res = mm_blind.assess(
            root_id=rid,
            features=f_5,
            super_class=r["super_class"],
            cell_type=r["cell_type"],
            has_soma_annotation=r["has_soma_x"],
            total_chemical_synapses=r["total_chemical_synapses"],
            proofreading_status=None,
        )
        r["pred_4_multimodal_blind"] = (
            "abstain" if mm_res.abstained else (mm_res.decision == "anomaly_detected")
        )
        r["mm_score"] = mm_res.combined_score
        r["mm_flags"] = mm_res.summary_flags

        # 5. Reference with proofreading status metadata (explicitly upper-bound reference only)
        mm_with_meta = mm_meta.assess(
            root_id=rid,
            features=f_5,
            super_class=r["super_class"],
            cell_type=r["cell_type"],
            has_soma_annotation=r["has_soma_x"],
            total_chemical_synapses=r["total_chemical_synapses"],
            proofreading_status=r["status_label"],
        )
        r["pred_5_with_status_metadata_ref"] = mm_with_meta.decision in (
            "verified_segmentation_issue",
            "anomaly_detected",
        )

    # Check whether a leakage-free L2-regularized Logistic Regression (pure NumPy) adds signal
    ml_eval: dict[str, Any] = {}
    try:
        feat_keys = [
            "raw_components",
            "healed_components",
            "largest_component_fraction",
            "bridged_edges_count",
            "max_bridged_gap_um",
            "sum_bridged_gap_um",
            "healed_cable_um",
            "max_seg_um",
            "long_jump_fraction",
            "hairpin_fraction",
            "radius_median_nm",
            "thin_radius_fraction",
            "branch_to_leaf_ratio",
            "branch_density_per_100um",
            "healed_only_short_terminal_fraction",
            "tortuosity",
        ]
        X_cal = np.array([[float(r["feat_5um"][k]) for k in feat_keys] for r in cal_records], dtype=np.float64)
        y_cal = np.array([1.0 if r["is_outlier_seg"] else 0.0 for r in cal_records], dtype=np.float64)
        X_eval = np.array([[float(r["feat_5um"][k]) for k in feat_keys] for r in eval_records], dtype=np.float64)

        mu = np.mean(X_cal, axis=0)
        sd = np.where(np.std(X_cal, axis=0) > 1e-8, np.std(X_cal, axis=0), 1.0)
        Xc = (X_cal - mu) / sd
        Xe = (X_eval - mu) / sd

        pos_w = len(y_cal) / max(2.0 * float(np.sum(y_cal)), 1.0)
        neg_w = len(y_cal) / max(2.0 * float(len(y_cal) - np.sum(y_cal)), 1.0)
        sample_w = np.where(y_cal > 0.5, pos_w, neg_w)

        w = np.zeros(Xc.shape[1], dtype=np.float64)
        b = 0.0
        lr = 0.1
        reg = 0.5
        for _ in range(400):
            z = np.clip(Xc @ w + b, -30.0, 30.0)
            p = 1.0 / (1.0 + np.exp(-z))
            err = (p - y_cal) * sample_w
            w -= lr * ((Xc.T @ err) / len(y_cal) + reg * w / len(y_cal))
            b -= lr * float(np.mean(err))

        probs = 1.0 / (1.0 + np.exp(-np.clip(Xe @ w + b, -30.0, 30.0)))
        for r, prob in zip(eval_records, probs.tolist(), strict=True):
            r["pred_ml_logreg_blind"] = bool(prob >= 0.5)
        ranked_weights = sorted(
            ((k, round(float(wv), 4)) for k, wv in zip(feat_keys, w.tolist(), strict=True)),
            key=lambda kv: -abs(kv[1]),
        )
        ml_eval = {
            "model": "L2_LogisticRegression_balanced_NumPy_morphology_geometry_only",
            "features_used": feat_keys,
            "top_feature_weights": dict(ranked_weights[:8]),
            "held_out_metrics": _binary_metrics(eval_records, "pred_ml_logreg_blind"),
        }
    except Exception as exc:
        ml_eval = {"error": str(exc)}

    if cache_dirty:
        feat_cache_path.write_text(json.dumps(feat_cache), encoding="utf-8")

    # Healing masking quantification across all 160 real neurons
    healing_masking = {
        "raw_normal_fpr": _binary_metrics(
            [r for r in records if not r["is_outlier_seg"]], "pred_raw_unhealed_comp_gt2"
        )["false_positive_rate"],
        "healed_1um_normal_fpr": _binary_metrics(
            [r for r in records if not r["is_outlier_seg"]], "pred_healed_1um_comp_gt2"
        )["false_positive_rate"],
        "healed_5um_normal_fpr": _binary_metrics(
            [r for r in records if not r["is_outlier_seg"]], "pred_healed_5um_comp_gt2"
        )["false_positive_rate"],
        "raw_outlier_seg_comp_recall": _binary_metrics(records, "pred_raw_unhealed_comp_gt2")["recall"],
        "healed_1um_outlier_seg_comp_recall": _binary_metrics(records, "pred_healed_1um_comp_gt2")["recall"],
        "healed_5um_outlier_seg_comp_recall": _binary_metrics(records, "pred_healed_5um_comp_gt2")["recall"],
        "outlier_seg_mean_raw_components": round(
            float(np.mean([r["feat_raw"]["raw_components"] for r in records if r["is_outlier_seg"]])), 2
        ),
        "outlier_seg_mean_healed_5um_components": round(
            float(np.mean([r["feat_5um"]["healed_components"] for r in records if r["is_outlier_seg"]])), 2
        ),
        "normal_mean_raw_components": round(
            float(np.mean([r["feat_raw"]["raw_components"] for r in records if not r["is_outlier_seg"]])), 2
        ),
    }

    # Failure / error examples from held-out set (blind multimodal detector)
    fp_examples = [
        {
            "root_id": str(r["root_id"]),
            "group": r["group"],
            "super_class": r["super_class"],
            "cell_type": r["cell_type"],
            "flags": r["mm_flags"],
            "score": r["mm_score"],
            "raw_components": r["feat_raw"]["raw_components"],
            "healed_cable_um": r["feat_5um"]["healed_cable_um"],
        }
        for r in eval_records
        if not r["is_outlier_seg"] and r["pred_4_multimodal_blind"] is True
    ][:5]
    fn_examples = [
        {
            "root_id": str(r["root_id"]),
            "group": r["group"],
            "super_class": r["super_class"],
            "cell_type": r["cell_type"],
            "flags": r["mm_flags"],
            "score": r["mm_score"],
            "raw_components": r["feat_raw"]["raw_components"],
            "healed_components": r["feat_5um"]["healed_components"],
            "healed_cable_um": r["feat_5um"]["healed_cable_um"],
        }
        for r in eval_records
        if r["is_outlier_seg"] and r["pred_4_multimodal_blind"] is not True
    ][:5]

    # Separate Synthetic Perturbation Robustness Experiment (n=16 held-out normal * 2 = 32)
    synth_records: list[dict[str, Any]] = []
    normal_eval = [r for r in eval_records if r["group"] == "proofread_standard"][:16]
    for idx, r in enumerate(normal_eval):
        rid = r["root_id"]
        h5 = healed_cache_5um[rid]
        # Clean control
        res_clean = frozen_qc.assess_single(
            root_id=rid,
            cell_type=r["cell_type"],
            super_class=r["super_class"],
            annotation_status=None,
            config=frozen_cfg,
            context=ctx,
        )
        synth_records.append(
            {"is_outlier_seg": False, "pred": res_clean.qc_status != QCStatus.PASSED}
        )
        # Perturbed
        sid = rid + 200000 + idx
        if idx % 2 == 0:
            trunc_n = max(10, len(h5) // 20)
            p_nodes = [dict(n) for n in h5[:trunc_n]]
            kept = {n["node_id"] for n in p_nodes}
            for n in p_nodes:
                if n["parent_id"] not in kept:
                    n["parent_id"] = -1
        else:
            p_nodes = [dict(n) for n in h5]
            cuts = 0
            for n in p_nodes[10:]:
                if n["parent_id"] != -1:
                    n["parent_id"] = -1
                    cuts += 1
                    if cuts >= 3:
                        break
        frozen_adapter.override_skeletons[sid] = SkeletonData(
            root_id=sid, nodes=p_nodes, coordinate_units="nm", has_soma=False
        )
        res_p = frozen_qc.assess_single(
            root_id=sid,
            cell_type=r["cell_type"],
            super_class=r["super_class"],
            annotation_status=None,
            config=frozen_cfg,
            context=ctx,
        )
        synth_records.append({"is_outlier_seg": True, "pred": res_p.qc_status != QCStatus.PASSED})

    report = {
        "experiment": "Independent Morphology & Multimodal QC Validation",
        "connectivity_modality_loaded": conn_deg is not None,
        "sample_sizes": {
            "total": len(records),
            "calibration": len(cal_records),
            "held_out": len(eval_records),
        },
        "calibration_derived_thresholds_no_status_leakage": cal_thresholds,
        "healing_masking_quantification": healing_masking,
        "held_out_evaluation_no_status_leakage": {
            "0_frozen_phase19_topology_baseline": _binary_metrics(eval_records, "pred_0_frozen_phase19"),
            "1_nontarget_metadata_only": _binary_metrics(eval_records, "pred_1_metadata_nontarget_only"),
            "2_topology_only": _binary_metrics(eval_records, "pred_2_topology_only"),
            "3_geometry_only": _binary_metrics(eval_records, "pred_3_geometry_only"),
            "4_multimodal_blind_with_abstention": _binary_metrics(eval_records, "pred_4_multimodal_blind"),
            "4b_multimodal_blind_abstain_as_triage_flag": _binary_metrics(
                eval_records, "pred_4_multimodal_blind", treat_abstain_as_negative=False
            ),
            "5_with_target_status_metadata_upper_bound": _binary_metrics(eval_records, "pred_5_with_status_metadata_ref"),
        },
        "held_out_subgroups_multimodal_blind": {
            "by_annotation_category": _subgroup_breakdown(eval_records, lambda r: r["group"], "pred_4_multimodal_blind"),
            "by_super_class": _subgroup_breakdown(eval_records, lambda r: r["super_class"], "pred_4_multimodal_blind"),
            "by_size_quartile": _subgroup_breakdown(eval_records, lambda r: r["size_quartile"], "pred_4_multimodal_blind"),
        },
        "held_out_ml_justification_check": ml_eval,
        "held_out_false_positives_examples": fp_examples,
        "held_out_false_negatives_examples": fn_examples,
        "separate_synthetic_perturbation_robustness": _binary_metrics(synth_records, "pred"),
        "duration_sec": round(time.perf_counter() - t0, 2),
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    res = run_phase26_27()
    print(json.dumps(res, indent=2))
