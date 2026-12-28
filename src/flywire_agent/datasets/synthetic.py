"""Deterministic synthetic FAFB/FlyWire-compatible fixture dataset.

All IDs and measurements in this module are clearly marked as synthetic test fixtures
(prefix 720575940990xxxxxx) and must NEVER be presented as real FlyWire neuron IDs.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, ClassVar

from flywire_agent.datasets.base import (
    ConnectomeAdapter,
    LineageLookupResult,
    SkeletonData,
    SnapshotInfo,
)
from flywire_agent.datasets.errors import SnapshotUnavailableError
from flywire_agent.schemas.common import SnapshotContext
from flywire_agent.schemas.plan import EntityQuerySpec
from flywire_agent.storage.cache import LocalCache


def _build_tree_skeleton(
    root_id: int,
    *,
    num_branches: int,
    segment_um: float,
    components: int = 1,
    has_soma: bool = True,
    short_stubs: int = 0,
    synapse_offsets: int = 4,
) -> SkeletonData:
    """Build a deterministic SWC-like skeleton tree in micrometres for testing."""
    nodes: list[dict[str, Any]] = []
    node_id = 1
    for comp in range(components):
        base_x = 100.0 + comp * 50.0
        root_node_id = node_id
        nodes.append(
            {
                "node_id": root_node_id,
                "parent_id": -1,
                "x": base_x,
                "y": 50.0,
                "z": 25.0,
                "radius": 2.5 if (comp == 0 and has_soma) else 0.6,
            }
        )
        node_id += 1
        # Backbone
        prev = root_node_id
        for step in range(1, 5):
            nodes.append(
                {
                    "node_id": node_id,
                    "parent_id": prev,
                    "x": base_x + step * segment_um,
                    "y": 50.0,
                    "z": 25.0,
                    "radius": 0.8,
                }
            )
            prev = node_id
            node_id += 1
        # Symmetric branches from backbone nodes
        for b in range(num_branches):
            parent = root_node_id + 1 + (b % 4)
            sign = 1.0 if b % 2 == 0 else -1.0
            b1 = node_id
            nodes.append(
                {
                    "node_id": b1,
                    "parent_id": parent,
                    "x": nodes[parent - 1]["x"] + 0.5 * segment_um,
                    "y": 50.0 + sign * segment_um,
                    "z": 25.0,
                    "radius": 0.4,
                }
            )
            node_id += 1
            nodes.append(
                {
                    "node_id": node_id,
                    "parent_id": b1,
                    "x": nodes[parent - 1]["x"] + segment_um,
                    "y": 50.0 + sign * 2.0 * segment_um,
                    "z": 25.0,
                    "radius": 0.3,
                }
            )
            node_id += 1
        # Artificial tiny stubs (< 1.5 um terminal twigs) for anomaly testing
        for s in range(short_stubs):
            parent = root_node_id + 1 + (s % 4)
            nodes.append(
                {
                    "node_id": node_id,
                    "parent_id": parent,
                    "x": nodes[parent - 1]["x"] + 0.4,
                    "y": nodes[parent - 1]["y"] + 0.3 * (1 if s % 2 == 0 else -1),
                    "z": 25.0,
                    "radius": 0.2,
                }
            )
            node_id += 1
    syn_pts = [
        (float(n["x"]), float(n["y"]), float(n["z"]))
        for n in nodes[1 : 1 + min(synapse_offsets, len(nodes) - 1)]
    ]
    return SkeletonData(
        root_id=root_id,
        nodes=nodes,
        coordinate_units="um",
        has_soma=has_soma,
        soma_node_id=1 if has_soma else None,
        synapse_positions_um=syn_pts,
    )


class SyntheticFlyWireAdapter(ConnectomeAdapter):
    """Deterministic offline synthetic connectome modelling FAFB snapshots and drift."""

    SNAPSHOTS: ClassVar[dict[int, SnapshotInfo]] = {
        500: SnapshotInfo(
            version=500,
            utc_timestamp=datetime(2022, 6, 1, 0, 0, tzinfo=UTC),
            release_tag="v500-retired",
            available=False,
            notes="Simulated retired historical CAVE materialization unavailable on server.",
        ),
        630: SnapshotInfo(
            version=630,
            utc_timestamp=datetime(2023, 3, 21, 8, 0, tzinfo=UTC),
            release_tag="v630-synthetic",
            available=True,
            notes="Synthetic historical snapshot prior to v783 proofreading edits.",
        ),
        783: SnapshotInfo(
            version=783,
            utc_timestamp=datetime(2023, 10, 1, 0, 0, tzinfo=UTC),
            release_tag="v783-synthetic",
            available=True,
            notes="Synthetic public baseline matching FlyWire v783 schema.",
        ),
        810: SnapshotInfo(
            version=810,
            utc_timestamp=datetime(2024, 6, 15, 0, 0, tzinfo=UTC),
            release_tag="v810-synthetic",
            available=True,
            notes="Synthetic post-v783 snapshot with additional split/merge drift.",
        ),
    }

    # Synthetic neuron IDs (prefix 720575940990xxxxxx; explicitly NOT biological FlyWire IDs)
    NEURONS_783: ClassVar[list[dict[str, Any]]] = [
        {
            "root_id": 720575940990000001,
            "supervoxel_id": 78000000000000001,
            "cell_type": "LC4",
            "hemibrain_type": "LC4",
            "super_class": "visual_projection",
            "flow": "intrinsic",
            "side": "left",
            "top_nt": "acetylcholine",
            "top_nt_conf": 0.84,
            "pos_x": 83500.0,
            "pos_y": 57000.0,
            "pos_z": 4050.0,
            "soma_x": 83500.0,
            "soma_y": 57000.0,
            "soma_z": 4050.0,
            "nucleus_id": 990001,
            "status": "",
        },
        {
            "root_id": 720575940990000002,
            "supervoxel_id": 78000000000000002,
            "cell_type": "LPLC2",
            "hemibrain_type": "LPLC2",
            "super_class": "visual_projection",
            "flow": "intrinsic",
            "side": "left",
            "top_nt": "acetylcholine",
            "top_nt_conf": 0.79,
            "pos_x": 89700.0,
            "pos_y": 47400.0,
            "pos_z": 4850.0,
            "soma_x": 89700.0,
            "soma_y": 47400.0,
            "soma_z": 4850.0,
            "nucleus_id": 990002,
            "status": "",
        },
        {
            "root_id": 720575940990000003,
            "supervoxel_id": 78000000000000003,
            "cell_type": "DNp01",
            "hemibrain_type": "Giant Fiber",
            "super_class": "descending",
            "flow": "efferent",
            "side": "left",
            "top_nt": "acetylcholine",
            "top_nt_conf": 0.88,
            "pos_x": 122000.0,
            "pos_y": 51000.0,
            "pos_z": 3500.0,
            "soma_x": 122000.0,
            "soma_y": 51000.0,
            "soma_z": 3500.0,
            "nucleus_id": 990003,
            "status": "",
        },
        {
            "root_id": 720575940990000004,
            "supervoxel_id": 78000000000000004,
            "cell_type": "GNG_IN_syn",
            "hemibrain_type": "GNG_IN_syn",
            "super_class": "central",
            "flow": "intrinsic",
            "side": "left",
            "top_nt": "gaba",
            "top_nt_conf": 0.91,
            "pos_x": 124500.0,
            "pos_y": 54000.0,
            "pos_z": 3600.0,
            "soma_x": 124500.0,
            "soma_y": 54000.0,
            "soma_z": 3600.0,
            "nucleus_id": 990004,
            "status": "",
        },
        {
            "root_id": 720575940990000005,
            "supervoxel_id": 78000000000000005,
            "cell_type": "KCab-p",
            "hemibrain_type": "KCab-p",
            "super_class": "Kenyon_Cell",
            "flow": "intrinsic",
            "side": "left",
            "top_nt": "acetylcholine",
            "top_nt_conf": 0.72,
            "pos_x": 114300.0,
            "pos_y": 25700.0,
            "pos_z": 4690.0,
            "soma_x": 114300.0,
            "soma_y": 25700.0,
            "soma_z": 4690.0,
            "nucleus_id": 990005,
            "status": "",
        },
        {
            "root_id": 720575940990000006,
            "supervoxel_id": 78000000000000006,
            "cell_type": "MBON01",
            "hemibrain_type": "MBON01",
            "super_class": "central",
            "flow": "intrinsic",
            "side": "left",
            "top_nt": "gaba",
            "top_nt_conf": 0.87,
            "pos_x": 116000.0,
            "pos_y": 28000.0,
            "pos_z": 4500.0,
            "soma_x": 116000.0,
            "soma_y": 28000.0,
            "soma_z": 4500.0,
            "nucleus_id": 990006,
            "status": "",
        },
        {
            "root_id": 720575940990000007,
            "supervoxel_id": 78000000000000007,
            "cell_type": "EPG",
            "hemibrain_type": "EPG",
            "super_class": "central",
            "flow": "intrinsic",
            "side": "right",
            "top_nt": "acetylcholine",
            "top_nt_conf": 0.78,
            "pos_x": 138000.0,
            "pos_y": 24160.0,
            "pos_z": 3420.0,
            "soma_x": 138000.0,
            "soma_y": 24160.0,
            "soma_z": 3420.0,
            "nucleus_id": 990007,
            "status": "",
        },
        {
            "root_id": 720575940990000008,
            "supervoxel_id": 78000000000000008,
            "cell_type": "PEN_a",
            "hemibrain_type": "PEN_a",
            "super_class": "central",
            "flow": "intrinsic",
            "side": "right",
            "top_nt": "acetylcholine",
            "top_nt_conf": 0.81,
            "pos_x": 139200.0,
            "pos_y": 24500.0,
            "pos_z": 3440.0,
            "soma_x": None,
            "soma_y": None,
            "soma_z": None,
            "nucleus_id": None,
            "status": "outlier_seg",
        },
        {
            "root_id": 720575940990000009,
            "supervoxel_id": 78000000000000009,
            "cell_type": "ORPHAN_FRAG_syn",
            "hemibrain_type": "",
            "super_class": "central",
            "flow": "intrinsic",
            "side": "left",
            "top_nt": "glutamate",
            "top_nt_conf": 0.65,
            "pos_x": 126000.0,
            "pos_y": 52000.0,
            "pos_z": 3550.0,
            "soma_x": None,
            "soma_y": None,
            "soma_z": None,
            "nucleus_id": None,
            "status": "",
        },
        {
            "root_id": 720575940990000010,
            "supervoxel_id": 78000000000000010,
            "cell_type": "DN_MERGED_syn",
            "hemibrain_type": "",
            "super_class": "descending",
            "flow": "efferent",
            "side": "right",
            "top_nt": "acetylcholine",
            "top_nt_conf": 0.55,
            "pos_x": 141000.0,
            "pos_y": 50000.0,
            "pos_z": 3300.0,
            "soma_x": 141000.0,
            "soma_y": 50000.0,
            "soma_z": 3300.0,
            "nucleus_id": 990010,
            "status": "outlier_seg",
        },
        {
            "root_id": 720575940990000011,
            "supervoxel_id": 78000000000000011,
            "cell_type": "ISOLATED_ZERO_syn",
            "hemibrain_type": "",
            "super_class": "central",
            "flow": "intrinsic",
            "side": "center",
            "top_nt": "acetylcholine",
            "top_nt_conf": 0.80,
            "pos_x": 130000.0,
            "pos_y": 30000.0,
            "pos_z": 3000.0,
            "soma_x": 130000.0,
            "soma_y": 30000.0,
            "soma_z": 3000.0,
            "nucleus_id": 990011,
            "status": "",
        },
    ]

    # Directed anatomical edges in v783 (synapse counts, NOT physiological conductance)
    EDGES_783: ClassVar[list[dict[str, Any]]] = [
        {
            "pre_root_id": 720575940990000001,
            "post_root_id": 720575940990000003,
            "neuropil": "PLP_L",
            "syn_count": 48,
            "nt_type": "acetylcholine",
            "nt_conf": 0.84,
            "mean_cleft_score": 142.0,
        },
        {
            "pre_root_id": 720575940990000002,
            "post_root_id": 720575940990000003,
            "neuropil": "PLP_L",
            "syn_count": 36,
            "nt_type": "acetylcholine",
            "nt_conf": 0.79,
            "mean_cleft_score": 135.0,
        },
        {
            "pre_root_id": 720575940990000001,
            "post_root_id": 720575940990000004,
            "neuropil": "GNG",
            "syn_count": 14,
            "nt_type": "acetylcholine",
            "nt_conf": 0.84,
            "mean_cleft_score": 120.0,
        },
        {
            "pre_root_id": 720575940990000004,
            "post_root_id": 720575940990000003,
            "neuropil": "GNG",
            "syn_count": 22,
            "nt_type": "gaba",
            "nt_conf": 0.91,
            "mean_cleft_score": 148.0,
        },
        {
            "pre_root_id": 720575940990000003,
            "post_root_id": 720575940990000009,
            "neuropil": "GNG",
            "syn_count": 7,
            "nt_type": "acetylcholine",
            "nt_conf": 0.88,
            "mean_cleft_score": 95.0,
        },
        {
            "pre_root_id": 720575940990000005,
            "post_root_id": 720575940990000006,
            "neuropil": "MB_ML_L",
            "syn_count": 19,
            "nt_type": "acetylcholine",
            "nt_conf": 0.72,
            "mean_cleft_score": 131.0,
        },
        {
            "pre_root_id": 720575940990000007,
            "post_root_id": 720575940990000008,
            "neuropil": "EB",
            "syn_count": 31,
            "nt_type": "acetylcholine",
            "nt_conf": 0.78,
            "mean_cleft_score": 139.0,
        },
        {
            "pre_root_id": 720575940990000008,
            "post_root_id": 720575940990000007,
            "neuropil": "PB",
            "syn_count": 12,
            "nt_type": "acetylcholine",
            "nt_conf": 0.81,
            "mean_cleft_score": 128.0,
        },
        {
            "pre_root_id": 720575940990000003,
            "post_root_id": 720575940990000010,
            "neuropil": "GNG",
            "syn_count": 3,
            "nt_type": "acetylcholine",
            "nt_conf": 0.88,
            "mean_cleft_score": 68.0,
        },
    ]

    # Simulated historical v630 root IDs mapping into v783 (clean unchanged, merge, 1->many splits)
    LINEAGE_630_TO_783: ClassVar[dict[int, dict[str, Any]]] = {
        # Unchanged
        720575940990000001: {
            "candidates": [720575940990000001],
            "overlaps": {720575940990000001: 1.0},
            "shared_l2": {720575940990000001: 120},
            "total_l2": 120,
            "relation": "unchanged",
            "events": ["no_edits_between_630_and_783"],
        },
        # Many-to-one merge: two v630 fragments merged cleanly into DNp01 (..003)
        720575940990630003: {
            "candidates": [720575940990000003],
            "overlaps": {720575940990000003: 1.0},
            "shared_l2": {720575940990000003: 180},
            "total_l2": 180,
            "relation": "merge",
            "events": ["merge(720575940990630003 + 720575940990630999 -> 720575940990000003)"],
        },
        # Ambiguous 1-to-many split (55% vs 45%): MUST fail closed by default
        720575940990630010: {
            "candidates": [720575940990000001, 720575940990000002],
            "overlaps": {720575940990000001: 0.55, 720575940990000002: 0.45},
            "shared_l2": {720575940990000001: 55, 720575940990000002: 45},
            "total_l2": 100,
            "relation": "split",
            "events": ["split(720575940990630010 -> 720575940990000001, 720575940990000002)"],
        },
        # Asymmetric 1-to-many split (92% vs 8%): fail-closed by default, resolvable if policy permits
        720575940990630020: {
            "candidates": [720575940990000007, 720575940990000008],
            "overlaps": {720575940990000007: 0.92, 720575940990000008: 0.08},
            "shared_l2": {720575940990000007: 92, 720575940990000008: 8},
            "total_l2": 100,
            "relation": "split",
            "events": ["split(720575940990630020 -> 720575940990000007, 720575940990000008)"],
        },
    }

    # Simulated forward drift v783 -> v810
    LINEAGE_783_TO_810: ClassVar[dict[int, dict[str, Any]]] = {
        720575940990000001: {
            "candidates": [720575940990810001],
            "overlaps": {720575940990810001: 1.0},
            "shared_l2": {720575940990810001: 120},
            "total_l2": 120,
            "relation": "merge",
            "events": ["merge(720575940990000001 + twig -> 720575940990810001)"],
        },
        720575940990000003: {
            "candidates": [720575940990810003, 720575940990810099],
            "overlaps": {720575940990810003: 0.62, 720575940990810099: 0.38},
            "shared_l2": {720575940990810003: 112, 720575940990810099: 68},
            "total_l2": 180,
            "relation": "split",
            "events": ["split(720575940990000003 -> 720575940990810003, 720575940990810099)"],
        },
    }

    def __init__(
        self,
        context: SnapshotContext,
        *,
        cache: LocalCache | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        super().__init__(context, cache=cache, timeout_seconds=timeout_seconds)
        self._skeletons: dict[int, SkeletonData] = {
            720575940990000001: _build_tree_skeleton(
                720575940990000001, num_branches=8, segment_um=10.0, has_soma=True
            ),
            720575940990000002: _build_tree_skeleton(
                720575940990000002, num_branches=7, segment_um=10.0, has_soma=True
            ),
            720575940990000003: _build_tree_skeleton(
                720575940990000003, num_branches=10, segment_um=18.0, has_soma=True
            ),
            720575940990000004: _build_tree_skeleton(
                720575940990000004, num_branches=8, segment_um=11.0, has_soma=True
            ),
            # Naturally compact Kenyon cell: shorter cable length, valid single component with soma
            720575940990000005: _build_tree_skeleton(
                720575940990000005, num_branches=4, segment_um=4.5, has_soma=True
            ),
            720575940990000006: _build_tree_skeleton(
                720575940990000006, num_branches=9, segment_um=12.0, has_soma=True
            ),
            720575940990000007: _build_tree_skeleton(
                720575940990000007, num_branches=7, segment_um=9.5, has_soma=True
            ),
            # Known outlier_seg: missing soma + 2 components + short terminal stubs
            720575940990000008: _build_tree_skeleton(
                720575940990000008,
                num_branches=3,
                segment_um=5.0,
                components=2,
                has_soma=False,
                short_stubs=4,
            ),
            # Orphan fragment: tiny single-branch fragment, 3 disconnected components, no soma
            720575940990000009: _build_tree_skeleton(
                720575940990000009,
                num_branches=1,
                segment_um=2.0,
                components=3,
                has_soma=False,
                short_stubs=3,
            ),
            # False merge bloated descending neuron: 4 disconnected components + 10 stub twigs
            720575940990000010: _build_tree_skeleton(
                720575940990000010,
                num_branches=16,
                segment_um=22.0,
                components=4,
                has_soma=True,
                short_stubs=10,
            ),
            720575940990000011: _build_tree_skeleton(
                720575940990000011, num_branches=6, segment_um=9.0, has_soma=True
            ),
        }

    def discover_snapshots(self) -> list[SnapshotInfo]:
        self.log_request("discover_snapshots", {"mode": "synthetic_fixture"})
        return [self.SNAPSHOTS[k] for k in sorted(self.SNAPSHOTS)]

    def validate_snapshot(self, context: SnapshotContext) -> SnapshotInfo:
        version = context.materialization_version or 783
        info = self.SNAPSHOTS.get(version)
        self.log_request("validate_snapshot", {"version": version, "found": info is not None})
        if info is None or not info.available:
            raise SnapshotUnavailableError(
                f"Materialization snapshot {version} is unavailable (retired or unknown)."
            )
        return info

    def _active_neurons(self, version: int) -> list[dict[str, Any]]:
        if version in (630, 783):
            return self.NEURONS_783
        if version == 810:
            remapped = []
            for row in self.NEURONS_783:
                copy_row = dict(row)
                if copy_row["root_id"] == 720575940990000001:
                    copy_row["root_id"] = 720575940990810001
                remapped.append(copy_row)
            return remapped
        return self.NEURONS_783

    def resolve_root_lineage(
        self,
        root_id: int,
        source_materialization: int | None,
        target_materialization: int | None,
    ) -> LineageLookupResult:
        src = source_materialization or 783
        tgt = target_materialization or 783
        self.log_request(
            "resolve_root_lineage",
            {"root_id": str(root_id), "source": src, "target": tgt},
        )
        if tgt not in self.SNAPSHOTS or not self.SNAPSHOTS[tgt].available:
            return LineageLookupResult(
                source_root_id=root_id,
                source_materialization=src,
                target_materialization=tgt,
                is_valid_at_target=False,
                snapshot_unavailable=True,
                relation_hint="unavailable",
            )
        if src == 630 and tgt == 783 and root_id in self.LINEAGE_630_TO_783:
            rec = self.LINEAGE_630_TO_783[root_id]
            return LineageLookupResult(
                source_root_id=root_id,
                source_materialization=src,
                target_materialization=tgt,
                is_valid_at_target=(str(rec["relation"]) == "unchanged"),
                candidate_root_ids=list(rec["candidates"]),
                overlap_scores=dict(rec["overlaps"]),
                shared_l2_counts=dict(rec["shared_l2"]),
                total_source_l2_count=int(rec["total_l2"]),
                lineage_events=list(rec["events"]),
                relation_hint=str(rec["relation"]),
            )
        if src == 783 and tgt == 810 and root_id in self.LINEAGE_783_TO_810:
            rec = self.LINEAGE_783_TO_810[root_id]
            return LineageLookupResult(
                source_root_id=root_id,
                source_materialization=src,
                target_materialization=tgt,
                is_valid_at_target=False,
                candidate_root_ids=list(rec["candidates"]),
                overlap_scores=dict(rec["overlaps"]),
                shared_l2_counts=dict(rec["shared_l2"]),
                total_source_l2_count=int(rec["total_l2"]),
                lineage_events=list(rec["events"]),
                relation_hint=str(rec["relation"]),
            )
        known_ids = {int(n["root_id"]) for n in self._active_neurons(tgt)}
        if root_id in known_ids:
            return LineageLookupResult(
                source_root_id=root_id,
                source_materialization=src,
                target_materialization=tgt,
                is_valid_at_target=True,
                candidate_root_ids=[root_id],
                overlap_scores={root_id: 1.0},
                lineage_events=["exact_match_at_target_snapshot"],
                relation_hint="unchanged",
            )
        return LineageLookupResult(
            source_root_id=root_id,
            source_materialization=src,
            target_materialization=tgt,
            is_valid_at_target=False,
            candidate_root_ids=[],
            relation_hint="missing",
        )

    def lookup_supervoxel(self, supervoxel_id: int, context: SnapshotContext) -> int | None:
        version = context.materialization_version or 783
        self.validate_snapshot(context)
        for row in self._active_neurons(version):
            if int(row["supervoxel_id"]) == supervoxel_id:
                return int(row["root_id"])
        return None

    def query_annotations(
        self,
        entity_spec: EntityQuerySpec,
        context: SnapshotContext,
    ) -> list[dict[str, Any]]:
        version = context.materialization_version or 783
        self.validate_snapshot(context)
        rows = self._active_neurons(version)
        matched: list[dict[str, Any]] = []
        root_set = set(entity_spec.root_ids)
        sv_set = set(entity_spec.supervoxel_ids)
        ct_set = set(entity_spec.cell_types)
        hb_set = set(entity_spec.hemibrain_types)

        for row in rows:
            if root_set and int(row["root_id"]) in root_set:
                matched.append(dict(row))
                continue
            if sv_set and int(row["supervoxel_id"]) in sv_set:
                matched.append(dict(row))
                continue
            if ct_set and row.get("cell_type") in ct_set:
                matched.append(dict(row))
                continue
            if hb_set and row.get("hemibrain_type") in hb_set:
                matched.append(dict(row))
                continue
            if entity_spec.annotation_filters and all(
                str(row.get(k, "")) == v for k, v in entity_spec.annotation_filters.items()
            ):
                matched.append(dict(row))
                continue
            if entity_spec.coordinates:
                for sp in entity_spec.coordinates:
                    dx_um = (float(row["pos_x"]) - sp.x) * 0.004
                    dy_um = (float(row["pos_y"]) - sp.y) * 0.004
                    dz_um = (float(row["pos_z"]) - sp.z) * 0.040
                    if (dx_um**2 + dy_um**2 + dz_um**2) ** 0.5 <= sp.radius_um:
                        matched.append(dict(row))
                        break
        self.log_request("query_annotations", {"version": version, "matched": len(matched)})
        return matched

    def query_edges(
        self,
        root_ids: list[int],
        *,
        direction: str,
        context: SnapshotContext,
        min_synapses: int = 1,
        min_cleft_score: float | None = None,
        neuropils: list[str] | None = None,
        neurotransmitters: list[str] | None = None,
        min_nt_confidence: float | None = None,
        partner_cell_types: list[str] | None = None,
        limit: int = 5000,
    ) -> tuple[list[dict[str, Any]], bool]:
        version = context.materialization_version or 783
        self.validate_snapshot(context)
        seed_set = set(root_ids)
        neuron_by_id = {int(n["root_id"]): n for n in self._active_neurons(version)}
        np_set = set(neuropils or [])
        nt_set = {nt.lower() for nt in (neurotransmitters or [])}
        pct_set = set(partner_cell_types or [])

        results: list[dict[str, Any]] = []
        for edge in self.EDGES_783:
            pre = int(edge["pre_root_id"])
            post = int(edge["post_root_id"])
            if direction == "downstream" and pre not in seed_set:
                continue
            if direction == "upstream" and post not in seed_set:
                continue
            if direction == "both" and pre not in seed_set and post not in seed_set:
                continue
            if int(edge["syn_count"]) < min_synapses:
                continue
            if min_cleft_score is not None and float(edge["mean_cleft_score"]) < min_cleft_score:
                continue
            if np_set and edge["neuropil"] not in np_set:
                continue
            if nt_set and str(edge["nt_type"]).lower() not in nt_set:
                continue
            if min_nt_confidence is not None and float(edge["nt_conf"]) < min_nt_confidence:
                continue
            partner_id = post if pre in seed_set else pre
            partner_meta = neuron_by_id.get(partner_id, {})
            if pct_set and partner_meta.get("cell_type") not in pct_set:
                continue
            enriched = dict(edge)
            enriched["pre_cell_type"] = neuron_by_id.get(pre, {}).get("cell_type")
            enriched["post_cell_type"] = neuron_by_id.get(post, {}).get("cell_type")
            results.append(enriched)

        results.sort(key=lambda r: (-int(r["syn_count"]), int(r["pre_root_id"]), int(r["post_root_id"]), str(r["neuropil"])))
        complete = len(results) <= limit
        self.log_request("query_edges", {"version": version, "returned": min(len(results), limit)})
        return results[:limit], complete

    def query_raw_synapses(
        self,
        pre_root_ids: list[int],
        post_root_ids: list[int],
        context: SnapshotContext,
        limit: int = 5000,
    ) -> tuple[list[dict[str, Any]], bool]:
        self.validate_snapshot(context)
        pre_set = set(pre_root_ids)
        post_set = set(post_root_ids)
        neuron_by_id = {int(n["root_id"]): n for n in self.NEURONS_783}
        synapses: list[dict[str, Any]] = []
        for idx, edge in enumerate(self.EDGES_783):
            pre = int(edge["pre_root_id"])
            post = int(edge["post_root_id"])
            if pre_set and pre not in pre_set:
                continue
            if post_set and post not in post_set:
                continue
            pos = neuron_by_id.get(post, {})
            base_x = float(pos.get("pos_x", 100000.0))
            base_y = float(pos.get("pos_y", 50000.0))
            base_z = float(pos.get("pos_z", 3500.0))
            count = min(int(edge["syn_count"]), 10)
            for s in range(count):
                synapses.append(
                    {
                        "synapse_id": f"syn_{idx}_{s}",
                        "pre_root_id": pre,
                        "post_root_id": post,
                        "x": base_x + s * 5.0,
                        "y": base_y + s * 5.0,
                        "z": base_z + s * 1.0,
                        "cleft_score": float(edge["mean_cleft_score"]),
                        "neuropil": edge["neuropil"],
                        "predicted_nt": edge["nt_type"],
                        "nt_confidence": float(edge["nt_conf"]),
                    }
                )
        complete = len(synapses) <= limit
        return synapses[:limit], complete

    def get_skeleton(self, root_id: int, context: SnapshotContext) -> SkeletonData | None:
        self.validate_snapshot(context)
        skel = self._skeletons.get(root_id)
        if skel is None:
            return None
        neuron_meta = next((n for n in self.NEURONS_783 if int(n["root_id"]) == root_id), None)
        return SkeletonData(
            root_id=skel.root_id,
            nodes=list(skel.nodes),
            coordinate_units=skel.coordinate_units,
            has_soma=skel.has_soma,
            soma_node_id=skel.soma_node_id,
            proofreading_status=str(neuron_meta.get("status", "")) if neuron_meta else None,
            synapse_positions_um=list(skel.synapse_positions_um),
        )

    def get_reference_morphology_stats(
        self,
        stratum_key: str,
        stratify_by: str,
        context: SnapshotContext,
    ) -> dict[str, Any]:
        # Reference distributions per superclass/cell_type to avoid flagging naturally small Kenyon cells
        references: dict[str, dict[str, Any]] = {
            "Kenyon_Cell": {"mean_cable_um": 58.0, "std_cable_um": 15.0, "n": 5177},
            "KCab-p": {"mean_cable_um": 58.0, "std_cable_um": 15.0, "n": 400},
            "visual_projection": {"mean_cable_um": 205.0, "std_cable_um": 45.0, "n": 8500},
            "central": {"mean_cable_um": 235.0, "std_cable_um": 60.0, "n": 32000},
            "descending": {"mean_cable_um": 460.0, "std_cable_um": 110.0, "n": 1300},
        }
        return references.get(
            stratum_key, {"mean_cable_um": 100.0, "std_cable_um": 40.0, "n": 1000}
        )
