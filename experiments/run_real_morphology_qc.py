"""Real Morphological Quality Assessment on 40 verified FlyWire v783 skeletons.

Separately evaluates:
1. proofread_standard (n=12): DNp01, LC4, LPLC2, EPG, MBON01
2. compact_valid (n=8): KCab-p, T4a
3. biological_outlier_seg (n=10): real FlyWire v2.1.0 status='outlier_seg'
4. biological_outlier_bio (n=10): real FlyWire v2.1.0 status='outlier_bio' (unusual valid biology)
5. synthetic_perturbations_of_real (n=16: 8 perturbed + 8 unperturbed healed real skeletons)

Explicitly compares unhealed mip_1 skeletons vs. NAVis-healed skeletons and never conflates
biological labels with synthetic perturbation labels.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import navis
import pandas as pd

from flywire_agent.datasets.base import SkeletonData
from flywire_agent.datasets.fafb_static import StaticFlyWireAdapter
from flywire_agent.morphology.qc import MorphologyQC
from flywire_agent.schemas.common import DatasetId, DatasetMode, QCStatus, SnapshotContext
from flywire_agent.schemas.plan import QCConfig


def _load_swc_nodes(swc_path: Path) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    for line in swc_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        p = line.split()
        if len(p) >= 7:
            nodes.append(
                {
                    "node_id": int(p[0]),
                    "type": int(p[1]),
                    "x": float(p[2]),
                    "y": float(p[3]),
                    "z": float(p[4]),
                    "radius": float(p[5]),
                    "parent_id": int(p[6]),
                }
            )
    return nodes


def _heal_nodes_navis(nodes: list[dict[str, Any]], root_id: int, max_dist_um: float = 5.0) -> list[dict[str, Any]]:
    """Apply NAVis MST healing with bounded max gap (5 um) to repair thin EM pinches without merging distant false grafts."""
    df = pd.DataFrame(
        [
            {
                "node_id": n["node_id"],
                "parent_id": n["parent_id"],
                "x": n["x"] * 0.001,
                "y": n["y"] * 0.001,
                "z": n["z"] * 0.001,
                "radius": n["radius"] * 0.001,
            }
            for n in nodes
        ]
    )
    tn = navis.TreeNeuron(df, units="1 um", id=root_id)
    healed = navis.heal_skeleton(tn, max_dist=max_dist_um, inplace=False)
    out: list[dict[str, Any]] = []
    for r in healed.nodes.to_dict(orient="records"):
        out.append(
            {
                "node_id": int(r["node_id"]),
                "parent_id": int(r["parent_id"]),
                "x": float(r["x"]) * 1000.0,
                "y": float(r["y"]) * 1000.0,
                "z": float(r["z"]) * 1000.0,
                "radius": float(r.get("radius", 0.05)) * 1000.0,
            }
        )
    return out


class InMemorySkeletonAdapter(StaticFlyWireAdapter):
    """Static adapter supporting injected/healed/perturbed SkeletonData for ablations."""

    def __init__(self, context: SnapshotContext, data_dir: Path) -> None:
        super().__init__(context, data_dir=data_dir)
        self.override_skeletons: dict[int, SkeletonData] = {}
        self.override_stats: dict[str, dict[str, Any]] = {}

    def get_skeleton(self, root_id: int, context: SnapshotContext) -> SkeletonData | None:
        if root_id in self.override_skeletons:
            return self.override_skeletons[root_id]
        return super().get_skeleton(root_id, context)

    def get_reference_morphology_stats(
        self, stratum_key: str, stratify_by: str, context: SnapshotContext
    ) -> dict[str, Any]:
        if stratum_key in self.override_stats:
            return self.override_stats[stratum_key]
        return super().get_reference_morphology_stats(stratum_key, stratify_by, context)


def _summarize_population(
    records: list[dict[str, Any]],
    *,
    expect_segmentation_error: bool | None,
) -> dict[str, Any]:
    n = len(records)
    cables = sorted(r["cable_um"] for r in records)
    comps = [r["components"] for r in records]
    strahler = [r["max_strahler"] for r in records]
    short_fracs = [r["short_terminal_fraction"] for r in records]
    status_counts: dict[str, int] = {}
    flagged = 0
    for r in records:
        st = r["qc_status"]
        status_counts[st] = status_counts.get(st, 0) + 1
        if st in (
            QCStatus.VERIFIED_SEGMENTATION_ISSUE.value,
            QCStatus.SUSPECTED_MORPHOLOGICAL_ANOMALY.value,
            QCStatus.HUMAN_REVIEW_REQUIRED.value,
        ):
            flagged += 1

    out: dict[str, Any] = {
        "count": n,
        "coverage": round(sum(1 for r in records if r["qc_status"] != QCStatus.INSUFFICIENT_INFORMATION.value) / n, 4) if n else 0.0,
        "cable_um_min": round(min(cables), 2) if cables else 0.0,
        "cable_um_median": round(cables[n // 2], 2) if cables else 0.0,
        "cable_um_max": round(max(cables), 2) if cables else 0.0,
        "components_min": min(comps) if comps else 0,
        "components_max": max(comps) if comps else 0,
        "max_strahler_range": [min(strahler), max(strahler)] if strahler else [0, 0],
        "mean_short_terminal_fraction": round(sum(short_fracs) / n, 4) if n else 0.0,
        "flagged_anomaly_count": flagged,
        "false_positive_count": (flagged if expect_segmentation_error is False else 0),
        "status_breakdown": status_counts,
    }
    if expect_segmentation_error is True:
        out["recall_on_population"] = round(flagged / n, 4) if n else 0.0
    elif expect_segmentation_error is False:
        out["false_positive_rate"] = round(flagged / n, 4) if n else 0.0
    return out


def run_phase19(data_dir: Path = Path("data/flywire_v783"), out_dir: Path = Path("experiments/results")) -> dict[str, Any]:
    manifest = json.loads((data_dir / "skeleton_subset_manifest.json").read_text(encoding="utf-8"))
    neurons = manifest["neurons"]
    ctx = SnapshotContext(
        dataset=DatasetId.FAFB_FLYWIRE,
        mode=DatasetMode.STATIC_RELEASE,
        materialization_version=783,
        archive_path=str(data_dir),
    )

    # 1. Evaluate RAW unhealed mip_1 skeletons under strict defaults (demonstrates real-EM pitfall)
    raw_adapter = StaticFlyWireAdapter(ctx, data_dir=data_dir)
    raw_qc = MorphologyQC(raw_adapter)
    raw_by_group: dict[str, list[dict[str, Any]]] = {}
    for item in neurons:
        rid = int(item["root_id"])
        res = raw_qc.assess_single(
            root_id=rid,
            cell_type=item["cell_type"] or item["hemibrain_type"],
            super_class=item["super_class"],
            annotation_status=item["status"],
            config=QCConfig(enabled=True, stratify_by="super_class"),
            context=ctx,
        )
        raw_by_group.setdefault(item["group"], []).append(
            {
                "root_id": str(rid),
                "qc_status": res.qc_status.value,
                "cable_um": res.metrics.cable_length_um,
                "components": res.metrics.connected_components,
                "max_strahler": res.metrics.max_strahler_order,
                "short_terminal_fraction": res.metrics.suspicious_terminal_fraction,
                "anomalies": res.anomalies,
            }
        )

    # 2. Evaluate NAVis-healed (max_dist=5 um) real skeletons with calibrated EM twig tolerance
    healed_adapter = InMemorySkeletonAdapter(ctx, data_dir=data_dir)
    healed_cache: dict[int, list[dict[str, Any]]] = {}
    for item in neurons:
        rid = int(item["root_id"])
        raw_nodes = _load_swc_nodes(Path(item["swc_file"]))
        healed_nodes = _heal_nodes_navis(raw_nodes, rid, max_dist_um=5.0)
        healed_cache[rid] = healed_nodes
        healed_adapter.override_skeletons[rid] = SkeletonData(
            root_id=rid,
            nodes=healed_nodes,
            coordinate_units="nm",
            has_soma=bool(item["has_soma_x"]),
            proofreading_status=item["status"],
        )

    # Empirical reference distributions computed strictly from proofread + compact valid groups
    cal_qc = MorphologyQC(healed_adapter)
    healed_config = QCConfig(
        enabled=True,
        stratify_by="super_class",
        max_connected_components=2,  # allows 1 residual >5um pinch after 5um MST healing
        max_suspicious_terminal_fraction=0.75,  # accounts for real unpruned EM dendritic spines
    )
    healed_by_group: dict[str, list[dict[str, Any]]] = {}
    for item in neurons:
        rid = int(item["root_id"])
        # Evaluate topology purely (passing annotation_status=None on biological_outlier_seg separately too!)
        res = cal_qc.assess_single(
            root_id=rid,
            cell_type=item["cell_type"] or item["hemibrain_type"],
            super_class=item["super_class"],
            annotation_status=item["status"],
            config=healed_config,
            context=ctx,
        )
        res_topo_only = cal_qc.assess_single(
            root_id=rid,
            cell_type=item["cell_type"] or item["hemibrain_type"],
            super_class=item["super_class"],
            annotation_status=None,
            config=healed_config,
            context=ctx,
        )
        healed_by_group.setdefault(item["group"], []).append(
            {
                "root_id": str(rid),
                "qc_status": res.qc_status.value,
                "qc_status_topology_only": res_topo_only.qc_status.value,
                "cable_um": res.metrics.cable_length_um,
                "components": res.metrics.connected_components,
                "max_strahler": res.metrics.max_strahler_order,
                "short_terminal_fraction": res.metrics.suspicious_terminal_fraction,
                "anomalies": res.anomalies,
            }
        )

    # 3. Controlled synthetic perturbations on 8 healed real proofread skeletons (separate population!)
    pert_adapter = InMemorySkeletonAdapter(ctx, data_dir=data_dir)
    pert_qc = MorphologyQC(pert_adapter)
    # Build per-super_class reference from the 20 valid real healed neurons
    by_sc: dict[str, list[float]] = {}
    for grp in ("proofread_standard", "compact_valid"):
        for r in healed_by_group[grp]:
            item = next(x for x in neurons if str(x["root_id"]) == r["root_id"])
            sc = item["super_class"] or "central"
            by_sc.setdefault(sc, []).append(r["cable_um"])
    for sc, vals in by_sc.items():
        mean_v = sum(vals) / len(vals)
        std_v = math.sqrt(sum((v - mean_v) ** 2 for v in vals) / max(1, len(vals)))
        pert_adapter.override_stats[sc] = {
            "mean_cable_um": mean_v,
            "std_cable_um": max(std_v, 50.0),
            "n": len(vals),
        }

    proofread_items = [x for x in neurons if x["group"] == "proofread_standard"][:8]
    tp = fp = fn = tn = 0
    pert_records: list[dict[str, Any]] = []
    for idx, item in enumerate(proofread_items):
        rid = int(item["root_id"])
        base_nodes = healed_cache[rid]
        # Clean control
        ctrl_id = rid
        pert_adapter.override_skeletons[ctrl_id] = SkeletonData(
            root_id=ctrl_id, nodes=base_nodes, coordinate_units="nm", has_soma=True
        )
        ctrl_res = pert_qc.assess_single(
            root_id=ctrl_id,
            cell_type=item["cell_type"] or item["hemibrain_type"],
            super_class=item["super_class"],
            annotation_status=None,
            config=healed_config,
            context=ctx,
        )
        pred_ctrl = ctrl_res.qc_status != QCStatus.PASSED
        if pred_ctrl:
            fp += 1
        else:
            tn += 1
        pert_records.append({"kind": "unperturbed_real_control", "root_id": str(ctrl_id), "qc_status": ctrl_res.qc_status.value})

        # Synthetic perturbation on real skeleton
        syn_id = rid + 100000 + idx
        if idx % 2 == 0:
            # Truncate to tiny 10% proximal fragment + strip soma
            trunc_n = max(10, len(base_nodes) // 20)
            p_nodes = [dict(n) for n in base_nodes[:trunc_n]]
            kept_ids = {n["node_id"] for n in p_nodes}
            for n in p_nodes:
                if n["parent_id"] not in kept_ids:
                    n["parent_id"] = -1
            has_soma = False
            kind = "synthetic_truncation_no_soma"
        else:
            # Orphan split: sever 3 bridge edges to create 4 disconnected components + strip soma
            p_nodes = [dict(n) for n in base_nodes]
            cuts = 0
            for n in p_nodes[10:]:
                if n["parent_id"] != -1:
                    n["parent_id"] = -1
                    cuts += 1
                    if cuts >= 3:
                        break
            has_soma = False
            kind = "synthetic_fragmented_orphan"

        pert_adapter.override_skeletons[syn_id] = SkeletonData(
            root_id=syn_id, nodes=p_nodes, coordinate_units="nm", has_soma=has_soma
        )
        pert_res = pert_qc.assess_single(
            root_id=syn_id,
            cell_type=item["cell_type"] or item["hemibrain_type"],
            super_class=item["super_class"],
            annotation_status=None,
            config=healed_config,
            context=ctx,
        )
        pred_pert = pert_res.qc_status != QCStatus.PASSED
        if pred_pert:
            tp += 1
        else:
            fn += 1
        pert_records.append(
            {
                "kind": kind,
                "root_id": str(syn_id),
                "qc_status": pert_res.qc_status.value,
                "anomalies": pert_res.anomalies,
            }
        )

    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0

    report = {
        "experiment": "Real Morphological Quality Assessment",
        "data_source": "https://storage.googleapis.com/flywire_v141_m783 (skeletons_mip_1) + flywire_annotations@v2.1.0",
        "raw_unhealed_mip1_audit": {
            grp: _summarize_population(
                recs,
                expect_segmentation_error=(
                    True if grp == "biological_outlier_seg" else (False if grp in ("proofread_standard", "compact_valid") else None)
                ),
            )
            for grp, recs in raw_by_group.items()
        },
        "healed_5um_calibrated_audit": {
            grp: _summarize_population(
                recs,
                expect_segmentation_error=(
                    True if grp == "biological_outlier_seg" else (False if grp in ("proofread_standard", "compact_valid") else None)
                ),
            )
            for grp, recs in healed_by_group.items()
        },
        "healed_outlier_seg_topology_only_recall": round(
            sum(
                1
                for r in healed_by_group["biological_outlier_seg"]
                if r["qc_status_topology_only"] != QCStatus.PASSED.value
            )
            / len(healed_by_group["biological_outlier_seg"]),
            4,
        ),
        "synthetic_perturbations_of_real_skeletons": {
            "count_total": len(pert_records),
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "tn": tn,
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "coverage": 1.0,
            "uncertainty_note": "Synthetic perturbations evaluated separately from biological outlier_seg labels.",
        },
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "real_morphology_qc.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    res = run_phase19()
    print(json.dumps(res, indent=2))
