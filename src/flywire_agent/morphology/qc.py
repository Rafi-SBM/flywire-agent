"""Uncertainty-aware topological and morphological QC using skeleton geometry."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Any

import networkx as nx

from flywire_agent.datasets.base import ConnectomeAdapter, SkeletonData
from flywire_agent.schemas.common import QCStatus, SnapshotContext
from flywire_agent.schemas.plan import QCConfig
from flywire_agent.schemas.results import MorphologyMetrics, NeuronQCResult, QCReport


class MorphologyQC:
    """Stratified morphological anomaly detection (never claims proof of correctness)."""

    SHORT_TERMINAL_UM = 1.5

    def __init__(self, adapter: ConnectomeAdapter) -> None:
        self.adapter = adapter

    def assess_neurons(
        self,
        neurons: list[dict[str, Any]],
        config: QCConfig,
        context: SnapshotContext,
    ) -> QCReport:
        if not config.enabled:
            return QCReport(warnings=["Morphological QC disabled by configuration."])

        results: list[NeuronQCResult] = []
        counts: Counter[str] = Counter()
        for neuron in sorted(neurons, key=lambda n: int(n["root_id"])):
            rid = int(neuron["root_id"])
            res = self.assess_single(
                root_id=rid,
                cell_type=neuron.get("cell_type"),
                super_class=neuron.get("super_class"),
                annotation_status=neuron.get("status"),
                config=config,
                context=context,
            )
            results.append(res)
            counts[res.qc_status.value] += 1

        return QCReport(
            results=results,
            summary_counts=dict(sorted(counts.items())),
        )

    def assess_single(
        self,
        *,
        root_id: int,
        cell_type: str | None,
        super_class: str | None,
        annotation_status: str | None,
        config: QCConfig,
        context: SnapshotContext,
    ) -> NeuronQCResult:
        skel = self.adapter.get_skeleton(root_id, context)
        stratum_key = self._select_stratum(cell_type, super_class, config.stratify_by)
        ref = self.adapter.get_reference_morphology_stats(stratum_key, config.stratify_by, context)

        if skel is None or not skel.nodes:
            metrics = MorphologyMetrics(
                root_id=root_id,
                proofreading_status=annotation_status,
                reference_stratum=stratum_key,
                reference_sample_size=int(ref.get("n", 0)),
            )
            status = (
                QCStatus.VERIFIED_SEGMENTATION_ISSUE
                if annotation_status == "outlier_seg"
                else QCStatus.INSUFFICIENT_INFORMATION
            )
            return NeuronQCResult(
                root_id=root_id,
                cell_type=cell_type,
                super_class=super_class,
                qc_status=status,
                metrics=metrics,
                anomalies=["skeleton_unavailable"]
                + (["annotated_outlier_seg"] if annotation_status == "outlier_seg" else []),
                uncertainty_note="No skeleton available; reconstruction quality cannot be verified.",
            )

        metrics = self._compute_metrics(skel, annotation_status, stratum_key, ref)
        anomalies: list[str] = []

        if annotation_status == "outlier_seg":
            anomalies.append("annotated_outlier_seg")
        elif annotation_status == "outlier_bio":
            anomalies.append("annotated_outlier_bio")

        if metrics.connected_components > config.max_connected_components:
            anomalies.append(
                f"disconnected_components:{metrics.connected_components}>{config.max_connected_components}"
            )
        if (
            config.require_soma_for_intrinsic_central
            and not metrics.has_soma_annotation
            and (super_class in ("central", "visual_projection", "Kenyon_Cell", None))
        ):
            anomalies.append("missing_soma_annotation")

        if metrics.suspicious_terminal_fraction > config.max_suspicious_terminal_fraction:
            anomalies.append(
                f"high_short_terminal_fraction:{metrics.suspicious_terminal_fraction:.2f}"
            )

        if config.min_cable_length_um is not None and metrics.cable_length_um < config.min_cable_length_um:
            anomalies.append(f"below_min_cable_length:{metrics.cable_length_um:.1f}um")

        if metrics.cable_length_z_score is not None and metrics.cable_length_z_score < -2.2:
            anomalies.append(f"stratified_truncation_z:{metrics.cable_length_z_score:.2f}")
        elif metrics.cable_length_z_score is not None and metrics.cable_length_z_score > 2.5:
            anomalies.append(f"stratified_overgrowth_z:{metrics.cable_length_z_score:.2f}")

        if (
            metrics.synapse_attachment_consistency is not None
            and metrics.synapse_attachment_consistency < 0.70
        ):
            anomalies.append(
                f"low_synapse_attachment_consistency:{metrics.synapse_attachment_consistency:.2f}"
            )

        qc_status, uncertainty_note = self._classify_status(
            anomalies=anomalies,
            metrics=metrics,
            annotation_status=annotation_status,
        )
        return NeuronQCResult(
            root_id=root_id,
            cell_type=cell_type,
            super_class=super_class,
            qc_status=qc_status,
            metrics=metrics,
            anomalies=anomalies,
            uncertainty_note=uncertainty_note,
        )

    @staticmethod
    def _select_stratum(cell_type: str | None, super_class: str | None, stratify_by: str) -> str:
        if stratify_by == "cell_type" and cell_type:
            return cell_type
        if stratify_by == "super_class" and super_class:
            return super_class
        return "global"

    def _compute_metrics(
        self,
        skel: SkeletonData,
        annotation_status: str | None,
        stratum_key: str,
        ref: dict[str, Any],
    ) -> MorphologyMetrics:
        scale = 0.001 if skel.coordinate_units == "nm" else 1.0
        nodes_by_id: dict[int, dict[str, Any]] = {int(n["node_id"]): n for n in skel.nodes}
        children: dict[int, list[int]] = defaultdict(list)
        undirected = nx.Graph()
        directed = nx.DiGraph()

        for nid in nodes_by_id:
            undirected.add_node(nid)
            directed.add_node(nid)

        cable_um = 0.0
        roots: list[int] = []
        for nid, node in nodes_by_id.items():
            pid = int(node["parent_id"])
            if pid == -1 or pid not in nodes_by_id:
                roots.append(nid)
                continue
            parent = nodes_by_id[pid]
            dx = (float(node["x"]) - float(parent["x"])) * scale
            dy = (float(node["y"]) - float(parent["y"])) * scale
            dz = (float(node["z"]) - float(parent["z"])) * scale
            seg_len = math.sqrt(dx * dx + dy * dy + dz * dz)
            cable_um += seg_len
            undirected.add_edge(pid, nid, length_um=seg_len)
            directed.add_edge(pid, nid, length_um=seg_len)
            children[pid].append(nid)

        branch_nodes = [nid for nid in nodes_by_id if len(children[nid]) >= 2]
        leaf_nodes = [nid for nid in nodes_by_id if len(children[nid]) == 0]
        branch_count = len(branch_nodes)
        leaf_count = len(leaf_nodes)
        ratio = branch_count / leaf_count if leaf_count > 0 else 0.0
        components = nx.number_connected_components(undirected)
        max_strahler = self._compute_max_strahler(directed, roots)

        suspicious_terminals = 0
        for leaf in leaf_nodes:
            # Walk up degree-1/degree-2 trunk until nearest branch point (len(children) >= 2) or root
            # so dense EM vertex spacing (~50-150 nm) is not confused with short terminal twigs.
            branch_len_um = 0.0
            cur = leaf
            steps = 0
            while cur in nodes_by_id and steps < 50000:
                steps += 1
                pid = int(nodes_by_id[cur]["parent_id"])
                if pid not in nodes_by_id or not undirected.has_edge(pid, cur):
                    break
                branch_len_um += float(undirected[pid][cur]["length_um"])
                if len(children[pid]) >= 2:
                    break
                cur = pid
            if branch_len_um < self.SHORT_TERMINAL_UM:
                suspicious_terminals += 1
        suspicious_frac = suspicious_terminals / leaf_count if leaf_count > 0 else 0.0

        syn_consistency: float | None = None
        if skel.synapse_positions_um:
            pts = [
                (float(n["x"]) * scale, float(n["y"]) * scale, float(n["z"]) * scale)
                for n in skel.nodes
            ]
            attached = 0
            for sx, sy, sz in skel.synapse_positions_um:
                min_d = min(
                    math.sqrt((sx - nx_) ** 2 + (sy - ny_) ** 2 + (sz - nz_) ** 2)
                    for nx_, ny_, nz_ in pts
                )
                if min_d <= 3.0:
                    attached += 1
            syn_consistency = attached / len(skel.synapse_positions_um)

        mean_cable_raw = ref.get("mean_cable_um")
        std_cable_raw = ref.get("std_cable_um")
        ref_n = int(ref.get("n", 0))
        z_score: float | None = None
        if ref_n > 0 and mean_cable_raw is not None and std_cable_raw is not None and float(std_cable_raw) > 0:
            z_score = (cable_um - float(mean_cable_raw)) / float(std_cable_raw)

        # Cross-validate single-component tree metrics with NAVis TreeNeuron when possible
        if components == 1 and len(nodes_by_id) > 1:
            try:
                import navis
                import pandas as pd

                swc_df = pd.DataFrame(
                    [
                        {
                            "node_id": int(n["node_id"]),
                            "parent_id": int(n["parent_id"]) if int(n["parent_id"]) in nodes_by_id else -1,
                            "x": float(n["x"]) * scale,
                            "y": float(n["y"]) * scale,
                            "z": float(n["z"]) * scale,
                            "radius": float(n.get("radius", 0.5)),
                        }
                        for n in skel.nodes
                    ]
                )
                tn = navis.TreeNeuron(swc_df, units="1 um", id=skel.root_id)
                cable_um = float(tn.cable_length)
                max_strahler = max(max_strahler, int(navis.strahler_index(tn).nodes["strahler_index"].max()))
            except Exception:
                pass

        return MorphologyMetrics(
            root_id=skel.root_id,
            node_count=len(nodes_by_id),
            cable_length_um=round(cable_um, 4),
            branch_count=branch_count,
            leaf_count=leaf_count,
            branch_to_leaf_ratio=round(ratio, 4),
            max_strahler_order=max_strahler,
            connected_components=components,
            has_soma_annotation=skel.has_soma,
            suspicious_terminal_branches=suspicious_terminals,
            suspicious_terminal_fraction=round(suspicious_frac, 4),
            synapse_attachment_consistency=syn_consistency,
            proofreading_status=annotation_status,
            reference_stratum=stratum_key,
            reference_sample_size=ref_n,
            cable_length_z_score=round(z_score, 4) if z_score is not None else None,
        )

    @staticmethod
    def _compute_max_strahler(directed: nx.DiGraph, roots: list[int]) -> int:
        if directed.number_of_nodes() == 0:
            return 0
        orders: dict[int, int] = {}
        try:
            topo = list(reversed(list(nx.topological_sort(directed))))
        except nx.NetworkXUnfeasible:
            return 1
        for node in topo:
            succ = list(directed.successors(node))
            if not succ:
                orders[node] = 1
            else:
                child_orders = [orders[c] for c in succ]
                max_o = max(child_orders)
                if child_orders.count(max_o) >= 2:
                    orders[node] = max_o + 1
                else:
                    orders[node] = max_o
        return max(orders.values(), default=0)

    @staticmethod
    def _classify_status(
        *,
        anomalies: list[str],
        metrics: MorphologyMetrics,
        annotation_status: str | None,
    ) -> tuple[QCStatus, str]:
        if annotation_status == "outlier_seg":
            return (
                QCStatus.VERIFIED_SEGMENTATION_ISSUE,
                "Neuron carries explicit FlyWire outlier_seg annotation indicating segmentation artifact.",
            )
        severe_frag = metrics.connected_components >= 3 and not metrics.has_soma_annotation
        if severe_frag:
            return (
                QCStatus.SUSPECTED_MORPHOLOGICAL_ANOMALY,
                "Fragmented multi-component skeleton without soma annotation (candidate orphan/split).",
            )
        if any(a.startswith("low_synapse_attachment_consistency") for a in anomalies):
            return (
                QCStatus.HUMAN_REVIEW_REQUIRED,
                "Synapse coordinates poorly aligned with skeleton; manual EM inspection required.",
            )
        structural_flags = [a for a in anomalies if a != "annotated_outlier_bio"]
        if structural_flags:
            return (
                QCStatus.SUSPECTED_MORPHOLOGICAL_ANOMALY,
                f"Detected topological anomalies ({', '.join(structural_flags)}); "
                "requires verification before causal/structural conclusions.",
            )
        if annotation_status == "outlier_bio":
            return (
                QCStatus.STRUCTURALLY_UNUSUAL_VALID,
                "Annotated as biological variant (outlier_bio) with intact single-component topology.",
            )
        return (
            QCStatus.PASSED,
            "No topological anomalies detected under stratified reference criteria; "
            "automated QC does not constitute proof of reconstruction perfection.",
        )
