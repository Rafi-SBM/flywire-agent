"""Modular, interpretable multimodal neuron quality assessment.

Integrates 9 evidence modalities with explicit abstention/uncertainty and strict
separation between blind evaluation (target status hidden) and metadata-assisted QC:
1. Structural topology (raw vs. healed components, largest-component fraction, healing delta)
2. Geometric discontinuities (long jump segments, hairpin angles, thin radii, bridged gaps)
3. Cable-length distributions (stratum z-scores when n >= 5)
4. Branching characteristics (branch/leaf ratio, branching density, short terminals)
5. Soma connectivity (soma annotation & whether soma lies inside largest raw component)
6. Cell-type-specific morphology (cell_type cable z-score when cell-type stratum n >= 3)
7. Synaptic spatial distribution (explicitly abstains when 9.49 GB synapse coords unavailable)
8. Connectivity consistency (synapse density per 100 um from proofread edges when available)
9. Proofreading metadata (disabled by default during blind evaluation to prevent target leakage)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import navis
import numpy as np
import pandas as pd


@dataclass(frozen=True)
class ModalityAssessment:
    modality: str
    available: bool
    anomaly_score: float  # [0.0, 1.0], higher = stronger anomaly signal
    flagged: bool
    abstention_reason: str | None = None
    evidence: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class MultimodalQCResult:
    root_id: int
    decision: str  # verified_segmentation_issue | anomaly_detected | no_anomaly_detected | uncertain_abstain
    abstained: bool
    combined_score: float
    uncertainty: float
    modalities: dict[str, ModalityAssessment]
    summary_flags: list[str]
    healing_masking_delta: dict[str, Any]


def heal_skeleton_fast(nodes: list[dict[str, Any]], root_id: int, max_dist_um: float = 5.0) -> list[dict[str, Any]]:
    """Apply bounded NAVis MST healing without losing raw coordinate scale (nm)."""
    if len(nodes) <= 1:
        return [dict(n) for n in nodes]
    df = pd.DataFrame(
        {
            "node_id": [int(n["node_id"]) for n in nodes],
            "parent_id": [int(n["parent_id"]) for n in nodes],
            "x": [float(n["x"]) * 0.001 for n in nodes],
            "y": [float(n["y"]) * 0.001 for n in nodes],
            "z": [float(n["z"]) * 0.001 for n in nodes],
            "radius": [float(n.get("radius", 50.0)) * 0.001 for n in nodes],
        }
    )
    tn = navis.TreeNeuron(df, units="1 um", id=root_id)
    healed = navis.heal_skeleton(tn, max_dist=max_dist_um, inplace=False)
    hnodes = healed.nodes
    return [
        {
            "node_id": int(nid),
            "parent_id": int(pid),
            "x": float(x) * 1000.0,
            "y": float(y) * 1000.0,
            "z": float(z) * 1000.0,
            "radius": float(r) * 1000.0,
        }
        for nid, pid, x, y, z, r in zip(
            hnodes["node_id"].tolist(),
            hnodes["parent_id"].tolist(),
            hnodes["x"].tolist(),
            hnodes["y"].tolist(),
            hnodes["z"].tolist(),
            hnodes["radius"].tolist(),
            strict=True,
        )
    ]


def extract_skeleton_features(
    raw_nodes: list[dict[str, Any]],
    *,
    healed_nodes: list[dict[str, Any]] | None = None,
    coordinate_units: str = "nm",
    soma_xyz_nm: tuple[float, float, float] | None = None,
) -> dict[str, Any]:
    """Extract vectorised topological and geometric features from raw and healed skeletons."""
    if not raw_nodes:
        return {"node_count": 0}

    scale_um = 0.001 if coordinate_units == "nm" else 1.0
    n = len(raw_nodes)
    node_ids = np.fromiter((int(r["node_id"]) for r in raw_nodes), dtype=np.int64, count=n)
    parent_ids = np.fromiter((int(r["parent_id"]) for r in raw_nodes), dtype=np.int64, count=n)
    coords = np.empty((n, 3), dtype=np.float64)
    coords[:, 0] = [float(r["x"]) * scale_um for r in raw_nodes]
    coords[:, 1] = [float(r["y"]) * scale_um for r in raw_nodes]
    coords[:, 2] = [float(r["z"]) * scale_um for r in raw_nodes]
    radii_nm = np.fromiter((float(r.get("radius", 50.0)) for r in raw_nodes), dtype=np.float64, count=n)
    if coordinate_units != "nm":
        radii_nm = radii_nm * 1000.0

    id_to_idx = {int(nid): idx for idx, nid in enumerate(node_ids)}
    p_idx = np.fromiter((id_to_idx.get(int(pid), -1) for pid in parent_ids), dtype=np.int64, count=n)

    # Disjoint-set union for fast O(N) connected component labeling on raw graph
    parent_uf = np.arange(n, dtype=np.int64)

    def _find(x: int) -> int:
        while parent_uf[x] != x:
            parent_uf[x] = parent_uf[parent_uf[x]]
            x = int(parent_uf[x])
        return x

    def _union(a: int, b: int) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            parent_uf[rb] = ra

    child_counts = np.zeros(n, dtype=np.int64)
    valid_edge_mask = p_idx >= 0
    edge_indices = np.flatnonzero(valid_edge_mask)
    for idx in edge_indices:
        p = int(p_idx[idx])
        child_counts[p] += 1
        _union(int(idx), p)

    comp_roots = np.fromiter((_find(i) for i in range(n)), dtype=np.int64, count=n)
    unique_roots, comp_counts = np.unique(comp_roots, return_counts=True)
    raw_components = len(unique_roots)
    largest_root = int(unique_roots[int(np.argmax(comp_counts))])
    largest_comp_frac = float(np.max(comp_counts) / n)

    diffs = coords[edge_indices] - coords[p_idx[edge_indices]]
    seg_lens = np.linalg.norm(diffs, axis=1)
    raw_cable_um = float(np.sum(seg_lens)) if len(seg_lens) else 0.0
    max_seg_um = float(np.max(seg_lens)) if len(seg_lens) else 0.0
    p99_seg_um = float(np.percentile(seg_lens, 99)) if len(seg_lens) else 0.0
    long_jump_frac = float(np.mean(seg_lens > 1.0)) if len(seg_lens) else 0.0

    # Consecutive segment hairpin turn angles (>150 deg sharp reversal on segments > 0.2 um)
    parent_of_parent = np.where(p_idx[edge_indices] >= 0, p_idx[p_idx[edge_indices]], -1)
    gp_mask = parent_of_parent >= 0
    if np.any(gp_mask):
        idx_valid = edge_indices[gp_mask]
        p_valid = p_idx[idx_valid]
        gp_valid = parent_of_parent[gp_mask]
        v1 = coords[p_valid] - coords[gp_valid]
        v2 = coords[idx_valid] - coords[p_valid]
        n1 = np.linalg.norm(v1, axis=1)
        n2 = np.linalg.norm(v2, axis=1)
        len_mask = (n1 > 0.2) & (n2 > 0.2)
        if np.any(len_mask):
            dots = np.sum(v1[len_mask] * v2[len_mask], axis=1)
            cos_a = np.clip(dots / (n1[len_mask] * n2[len_mask]), -1.0, 1.0)
            sharp_turns = int(np.sum(cos_a < -0.866))
            angle_checks = int(np.sum(len_mask))
        else:
            sharp_turns = 0
            angle_checks = 0
    else:
        sharp_turns = 0
        angle_checks = 0
    hairpin_frac = float(sharp_turns / angle_checks) if angle_checks > 0 else 0.0

    branch_count = int(np.sum(child_counts >= 2))
    leaf_indices = np.flatnonzero(child_counts == 0)
    leaf_count = len(leaf_indices)
    branch_to_leaf = float(branch_count / leaf_count) if leaf_count > 0 else 0.0
    branch_density_per_100um = float(branch_count / max(raw_cable_um / 100.0, 0.01))

    # Short terminal branch fraction along degree<=2 trunks
    seg_len_at_node = np.zeros(n, dtype=np.float64)
    seg_len_at_node[edge_indices] = seg_lens
    short_terminals = 0
    for leaf in leaf_indices:
        cur = int(leaf)
        blen = 0.0
        steps = 0
        while cur >= 0 and steps < 20000:
            steps += 1
            p = int(p_idx[cur])
            if p < 0:
                break
            blen += float(seg_len_at_node[cur])
            if child_counts[p] >= 2:
                break
            cur = p
        if blen < 1.5:
            short_terminals += 1
    short_terminal_frac = float(short_terminals / leaf_count) if leaf_count > 0 else 0.0

    # Bounding-box spatial span vs cable tortuosity
    bbox_span_um = float(np.linalg.norm(np.max(coords, axis=0) - np.min(coords, axis=0)))
    tortuosity = float(raw_cable_um / max(bbox_span_um, 1.0))

    # Soma connectivity against raw components
    soma_in_largest: bool | None = None
    if soma_xyz_nm is not None:
        soma_um = np.array([soma_xyz_nm[0] * 0.001, soma_xyz_nm[1] * 0.001, soma_xyz_nm[2] * 0.001])
        dist_all = np.linalg.norm(coords - soma_um, axis=1)
        nearest_idx = int(np.argmin(dist_all))
        if float(dist_all[nearest_idx]) <= 20.0:
            soma_in_largest = bool(comp_roots[nearest_idx] == largest_root)
        else:
            soma_in_largest = False

    # Compare raw vs healed edges (MST gap bridging delta)
    healed_components = raw_components
    bridged_edges = 0
    max_bridge_um = 0.0
    sum_bridge_um = 0.0
    healed_cable_um = raw_cable_um
    if healed_nodes:
        raw_edges_set = {
            tuple(sorted((int(node_ids[int(idx)]), int(node_ids[int(p_idx[idx])]))))
            for idx in edge_indices
        }
        hn = len(healed_nodes)
        h_nids = np.fromiter((int(r["node_id"]) for r in healed_nodes), dtype=np.int64, count=hn)
        h_pids = np.fromiter((int(r["parent_id"]) for r in healed_nodes), dtype=np.int64, count=hn)
        h_id_idx = {int(nid): i for i, nid in enumerate(h_nids)}
        h_coords = np.empty((hn, 3), dtype=np.float64)
        h_coords[:, 0] = [float(r["x"]) * scale_um for r in healed_nodes]
        h_coords[:, 1] = [float(r["y"]) * scale_um for r in healed_nodes]
        h_coords[:, 2] = [float(r["z"]) * scale_um for r in healed_nodes]
        h_uf = np.arange(hn, dtype=np.int64)

        def _hfind(x: int) -> int:
            while h_uf[x] != x:
                h_uf[x] = h_uf[h_uf[x]]
                x = int(h_uf[x])
            return x

        bridge_lens: list[float] = []
        tot_h = 0.0
        for i in range(hn):
            pi = h_id_idx.get(int(h_pids[i]), -1)
            if pi < 0:
                continue
            d = float(np.linalg.norm(h_coords[i] - h_coords[pi]))
            tot_h += d
            ra, rb = _hfind(i), _hfind(pi)
            if ra != rb:
                h_uf[rb] = ra
            ep = tuple(sorted((int(h_nids[i]), int(h_nids[pi]))))
            if ep not in raw_edges_set:
                bridge_lens.append(d)
        healed_components = len({_hfind(i) for i in range(hn)})
        bridged_edges = len(bridge_lens)
        max_bridge_um = float(max(bridge_lens)) if bridge_lens else 0.0
        sum_bridge_um = float(sum(bridge_lens))
        healed_cable_um = tot_h

    return {
        "node_count": n,
        "raw_components": raw_components,
        "healed_components": healed_components,
        "largest_component_fraction": round(largest_comp_frac, 4),
        "bridged_edges_count": bridged_edges,
        "max_bridged_gap_um": round(max_bridge_um, 4),
        "sum_bridged_gap_um": round(sum_bridge_um, 4),
        "raw_cable_um": round(raw_cable_um, 3),
        "healed_cable_um": round(healed_cable_um, 3),
        "max_seg_um": round(max_seg_um, 4),
        "p99_seg_um": round(p99_seg_um, 4),
        "long_jump_fraction": round(long_jump_frac, 5),
        "hairpin_fraction": round(hairpin_frac, 5),
        "radius_p10_nm": round(float(np.percentile(radii_nm, 10)), 2),
        "radius_median_nm": round(float(np.median(radii_nm)), 2),
        "radius_p95_nm": round(float(np.percentile(radii_nm, 95)), 2),
        "thin_radius_fraction": round(float(np.mean(radii_nm < 25.0)), 4),
        "branch_count": branch_count,
        "leaf_count": leaf_count,
        "branch_to_leaf_ratio": round(branch_to_leaf, 4),
        "branch_density_per_100um": round(branch_density_per_100um, 3),
        "short_terminal_fraction": round(short_terminal_frac, 4),
        "bbox_span_um": round(bbox_span_um, 3),
        "tortuosity": round(tortuosity, 3),
        "soma_in_largest_component": soma_in_largest,
    }


class MultimodalNeuronQC:
    """Interpretable rule/statistics multimodal QC framework with calibrated abstention."""

    def __init__(
        self,
        *,
        super_class_stats: dict[str, dict[str, float]] | None = None,
        cell_type_stats: dict[str, dict[str, float]] | None = None,
        calibrated_thresholds: dict[str, float] | None = None,
        use_proofreading_metadata: bool = False,
    ) -> None:
        self.super_class_stats = super_class_stats or {}
        self.cell_type_stats = cell_type_stats or {}
        self.thresholds = calibrated_thresholds or {
            "max_healed_components": 2.0,
            "min_largest_component_fraction": 0.45,
            "max_bridged_gap_sum_um": 25.0,
            "max_hairpin_fraction": 0.08,
            "max_thin_radius_fraction": 0.25,
            "min_cable_z": -2.2,
            "max_cable_z": 3.0,
            "max_short_terminal_fraction": 0.75,
            "min_synapses_per_100um": 0.5,
            "anomaly_score_threshold": 0.55,
            "abstain_score_low": 0.35,
            "abstain_score_high": 0.55,
        }
        self.use_proofreading_metadata = use_proofreading_metadata

    @classmethod
    def fit_from_calibration_valid(
        cls,
        valid_records: list[dict[str, Any]],
        *,
        use_proofreading_metadata: bool = False,
    ) -> MultimodalNeuronQC:
        """Fit strictly from calibration valid neurons (never reads held-out or outlier_seg labels)."""
        by_sc: dict[str, list[float]] = {}
        by_ct: dict[str, list[float]] = {}
        for rec in valid_records:
            cable = float(rec["features"]["healed_cable_um"])
            sc = rec.get("super_class")
            ct = rec.get("cell_type") or rec.get("hemibrain_type")
            if sc:
                by_sc.setdefault(str(sc), []).append(cable)
            if ct:
                by_ct.setdefault(str(ct), []).append(cable)

        def _stats(groups: dict[str, list[float]], min_n: int) -> dict[str, dict[str, float]]:
            out: dict[str, dict[str, float]] = {}
            for k, vals in groups.items():
                if len(vals) >= min_n:
                    arr = np.asarray(vals, dtype=np.float64)
                    out[k] = {
                        "mean": float(np.mean(arr)),
                        "std": max(float(np.std(arr)), 25.0),
                        "n": float(len(vals)),
                    }
            return out

        return cls(
            super_class_stats=_stats(by_sc, min_n=4),
            cell_type_stats=_stats(by_ct, min_n=3),
            use_proofreading_metadata=use_proofreading_metadata,
        )

    def assess(
        self,
        *,
        root_id: int,
        features: dict[str, Any],
        super_class: str | None = None,
        cell_type: str | None = None,
        has_soma_annotation: bool = False,
        synapse_attachment_consistency: float | None = None,
        total_chemical_synapses: int | None = None,
        proofreading_status: str | None = None,
    ) -> MultimodalQCResult:
        """Assess one neuron across all 9 modalities with explicit uncertainty and abstention."""
        t = self.thresholds
        modalities: dict[str, ModalityAssessment] = {}
        flags: list[str] = []

        if features.get("node_count", 0) == 0:
            modalities["structural_topology"] = ModalityAssessment(
                modality="structural_topology",
                available=False,
                anomaly_score=0.0,
                flagged=False,
                abstention_reason="skeleton_unavailable",
            )
            return MultimodalQCResult(
                root_id=root_id,
                decision="uncertain_abstain",
                abstained=True,
                combined_score=0.0,
                uncertainty=1.0,
                modalities=modalities,
                summary_flags=["skeleton_unavailable"],
                healing_masking_delta={},
            )

        # 1. Structural topology (raw vs healed + largest-component ratio)
        hc = int(features["healed_components"])
        rc = int(features["raw_components"])
        lfrac = float(features["largest_component_fraction"])
        br_sum = float(features["sum_bridged_gap_um"])
        topo_score = 0.0
        if hc > t["max_healed_components"]:
            topo_score += 0.65
            flags.append(f"residual_disconnected_components:{hc}")
        if lfrac < t["min_largest_component_fraction"]:
            topo_score += 0.35
            flags.append(f"low_raw_main_component_fraction:{lfrac:.2f}")
        if br_sum > t["max_bridged_gap_sum_um"]:
            topo_score += 0.30
            flags.append(f"heavy_healing_bridge_sum:{br_sum:.1f}um")
        topo_score = min(1.0, topo_score)
        modalities["structural_topology"] = ModalityAssessment(
            modality="structural_topology",
            available=True,
            anomaly_score=round(topo_score, 4),
            flagged=topo_score >= 0.5,
            evidence={
                "raw_components": rc,
                "healed_components": hc,
                "largest_component_fraction": lfrac,
                "bridged_edges_count": features["bridged_edges_count"],
                "sum_bridged_gap_um": br_sum,
            },
        )

        # 2. Geometric discontinuities
        hp = float(features["hairpin_fraction"])
        tr = float(features["thin_radius_fraction"])
        max_seg = float(features["max_seg_um"])
        geo_score = 0.0
        if hp > t["max_hairpin_fraction"]:
            geo_score += 0.5
            flags.append(f"high_hairpin_fraction:{hp:.3f}")
        if tr > t["max_thin_radius_fraction"]:
            geo_score += 0.4
            flags.append(f"excess_thin_radius:{tr:.3f}")
        if max_seg > 5.0:
            geo_score += 0.5
            flags.append(f"anomalous_segment_jump:{max_seg:.2f}um")
        geo_score = min(1.0, geo_score)
        modalities["geometric_discontinuities"] = ModalityAssessment(
            modality="geometric_discontinuities",
            available=True,
            anomaly_score=round(geo_score, 4),
            flagged=geo_score >= 0.5,
            evidence={
                "hairpin_fraction": hp,
                "thin_radius_fraction": tr,
                "max_seg_um": max_seg,
                "max_bridged_gap_um": features["max_bridged_gap_um"],
            },
        )

        # 3. Cable-length distributions (super_class calibration prior)
        cable = float(features["healed_cable_um"])
        sc_ref = self.super_class_stats.get(super_class or "")
        if sc_ref is not None:
            z_sc = (cable - sc_ref["mean"]) / sc_ref["std"]
            c_score = 0.8 if (z_sc < t["min_cable_z"] or z_sc > t["max_cable_z"]) else 0.0
            if c_score > 0:
                flags.append(f"super_class_cable_z:{z_sc:.2f}")
            modalities["cable_length_distribution"] = ModalityAssessment(
                modality="cable_length_distribution",
                available=True,
                anomaly_score=c_score,
                flagged=c_score >= 0.5,
                evidence={"healed_cable_um": cable, "super_class_z": round(z_sc, 3), "ref_n": int(sc_ref["n"])},
            )
        else:
            modalities["cable_length_distribution"] = ModalityAssessment(
                modality="cable_length_distribution",
                available=False,
                anomaly_score=0.0,
                flagged=False,
                abstention_reason="insufficient_super_class_calibration_reference",
                evidence={"healed_cable_um": cable},
            )

        # 4. Branching characteristics
        stf = float(features["short_terminal_fraction"])
        br_score = 0.7 if stf > t["max_short_terminal_fraction"] else 0.0
        if br_score > 0:
            flags.append(f"high_short_terminal_fraction:{stf:.3f}")
        modalities["branching_characteristics"] = ModalityAssessment(
            modality="branching_characteristics",
            available=True,
            anomaly_score=br_score,
            flagged=br_score >= 0.5,
            evidence={
                "branch_to_leaf_ratio": features["branch_to_leaf_ratio"],
                "branch_density_per_100um": features["branch_density_per_100um"],
                "short_terminal_fraction": stf,
            },
        )

        # 5. Soma connectivity
        silc = features.get("soma_in_largest_component")
        soma_score = 0.0
        if not has_soma_annotation and super_class in ("central", "visual_projection"):
            soma_score += 0.4
            flags.append("missing_soma_central_intrinsic")
        if silc is False:
            soma_score += 0.6
            flags.append("soma_disconnected_from_largest_component")
        soma_score = min(1.0, soma_score)
        modalities["soma_connectivity"] = ModalityAssessment(
            modality="soma_connectivity",
            available=True,
            anomaly_score=soma_score,
            flagged=soma_score >= 0.5,
            evidence={"has_soma_annotation": has_soma_annotation, "soma_in_largest_component": silc},
        )

        # 6. Cell-type-specific morphology
        ct_ref = self.cell_type_stats.get(cell_type or "")
        if ct_ref is not None:
            z_ct = (cable - ct_ref["mean"]) / ct_ref["std"]
            ct_score = 0.85 if abs(z_ct) > 2.5 else 0.0
            if ct_score > 0:
                flags.append(f"cell_type_cable_z:{z_ct:.2f}")
            modalities["cell_type_specific_morphology"] = ModalityAssessment(
                modality="cell_type_specific_morphology",
                available=True,
                anomaly_score=ct_score,
                flagged=ct_score >= 0.5,
                evidence={"cell_type": cell_type, "cell_type_z": round(z_ct, 3), "ref_n": int(ct_ref["n"])},
            )
        else:
            modalities["cell_type_specific_morphology"] = ModalityAssessment(
                modality="cell_type_specific_morphology",
                available=False,
                anomaly_score=0.0,
                flagged=False,
                abstention_reason="missing_cell_type_or_insufficient_type_reference",
            )

        # 7. Synaptic spatial distribution
        if synapse_attachment_consistency is not None:
            syn_sp_score = 0.85 if synapse_attachment_consistency < 0.70 else 0.0
            if syn_sp_score > 0:
                flags.append(f"low_synapse_attachment:{synapse_attachment_consistency:.2f}")
            modalities["synaptic_spatial_distribution"] = ModalityAssessment(
                modality="synaptic_spatial_distribution",
                available=True,
                anomaly_score=syn_sp_score,
                flagged=syn_sp_score >= 0.5,
                evidence={"attachment_consistency": synapse_attachment_consistency},
            )
        else:
            modalities["synaptic_spatial_distribution"] = ModalityAssessment(
                modality="synaptic_spatial_distribution",
                available=False,
                anomaly_score=0.0,
                flagged=False,
                abstention_reason="per_synapse_coordinates_unavailable_9.49GB_artifact_not_loaded",
            )

        # 8. Connectivity consistency
        if total_chemical_synapses is not None:
            dens = float(total_chemical_synapses) / max(cable / 100.0, 0.01)
            conn_score = 0.75 if (cable > 50.0 and dens < t["min_synapses_per_100um"]) else 0.0
            if conn_score > 0:
                flags.append(f"low_synapse_density:{dens:.2f}_per_100um")
            modalities["connectivity_consistency"] = ModalityAssessment(
                modality="connectivity_consistency",
                available=True,
                anomaly_score=conn_score,
                flagged=conn_score >= 0.5,
                evidence={"total_chemical_synapses": total_chemical_synapses, "synapses_per_100um": round(dens, 3)},
            )
        else:
            modalities["connectivity_consistency"] = ModalityAssessment(
                modality="connectivity_consistency",
                available=False,
                anomaly_score=0.0,
                flagged=False,
                abstention_reason="proofread_connectivity_table_not_loaded",
            )

        # 9. Proofreading metadata (strictly gated off during blind feature evaluation)
        if self.use_proofreading_metadata and proofreading_status is not None:
            meta_score = 1.0 if proofreading_status == "outlier_seg" else 0.0
            modalities["proofreading_metadata"] = ModalityAssessment(
                modality="proofreading_metadata",
                available=True,
                anomaly_score=meta_score,
                flagged=proofreading_status == "outlier_seg",
                evidence={"proofreading_status": proofreading_status},
            )
        else:
            modalities["proofreading_metadata"] = ModalityAssessment(
                modality="proofreading_metadata",
                available=False,
                anomaly_score=0.0,
                flagged=False,
                abstention_reason="excluded_to_prevent_target_status_leakage",
            )

        # Aggregate interpretable weighted score over available non-leakage modalities
        weights = {
            "structural_topology": 0.25,
            "geometric_discontinuities": 0.20,
            "cable_length_distribution": 0.15,
            "branching_characteristics": 0.10,
            "soma_connectivity": 0.15,
            "cell_type_specific_morphology": 0.10,
            "synaptic_spatial_distribution": 0.20,
            "connectivity_consistency": 0.15,
        }
        if (
            self.use_proofreading_metadata
            and modalities["proofreading_metadata"].available
            and modalities["proofreading_metadata"].flagged
        ):
            return MultimodalQCResult(
                    root_id=root_id,
                    decision="verified_segmentation_issue",
                    abstained=False,
                    combined_score=1.0,
                    uncertainty=0.0,
                    modalities=modalities,
                    summary_flags=["annotated_outlier_seg", *flags],
                    healing_masking_delta={
                        "raw_components": rc,
                        "healed_components": hc,
                        "components_hidden_by_healing": max(0, rc - hc),
                        "bridged_edges": features["bridged_edges_count"],
                    },
                )

        # Peak + weighted average fusion so strong single-modality defects are not diluted
        avail_mods = [m for k, m in modalities.items() if k in weights and m.available]
        w_sum = sum(weights[m.modality] for m in avail_mods)
        weighted_avg = (
            sum(weights[m.modality] * m.anomaly_score for m in avail_mods) / w_sum if w_sum > 0 else 0.0
        )
        max_mod_score = max((m.anomaly_score for m in avail_mods), default=0.0)
        combined = round(0.5 * max_mod_score + 0.5 * weighted_avg, 4)

        missing_core = sum(1 for m in modalities.values() if not m.available)
        uncertainty = round(min(1.0, 0.1 * missing_core + (0.35 if t["abstain_score_low"] <= combined <= t["abstain_score_high"] else 0.0)), 4)

        abstained = False
        if combined >= t["anomaly_score_threshold"]:
            decision = "anomaly_detected"
        elif t["abstain_score_low"] <= combined < t["anomaly_score_threshold"] or (len(avail_mods) < 4):
            decision = "uncertain_abstain"
            abstained = True
        else:
            decision = "no_anomaly_detected"

        return MultimodalQCResult(
            root_id=root_id,
            decision=decision,
            abstained=abstained,
            combined_score=combined,
            uncertainty=uncertainty,
            modalities=modalities,
            summary_flags=flags,
            healing_masking_delta={
                "raw_components": rc,
                "healed_components": hc,
                "components_hidden_by_healing": max(0, rc - hc),
                "bridged_edges": features["bridged_edges_count"],
            },
        )


def compute_wilson_ci(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Return 95% Wilson score confidence interval (low, high) for binomial proportions."""
    if total == 0:
        return (0.0, 0.0)
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return (round(max(0.0, center - half), 4), round(min(1.0, center + half), 4))
