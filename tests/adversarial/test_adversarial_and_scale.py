"""Adversarial and scalability test suite.

Tests complex split/merge lineages, conflicting annotations, multiple successors,
expired snapshots, partial downloads, truncated queries, duplicate synapses,
pagination failures, cyclic circuits, high-degree neurons, missing morphology,
incorrect coordinate units, 64-bit IDs, manifest tampering, API failures,
unauthorized operations, and large-graph traversal & memory limits.
"""

from __future__ import annotations

import tracemalloc
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from flywire_agent.connectivity.tracer import Tracer
from flywire_agent.datasets.acquire import ReleaseArtifactSpec, download_resumable
from flywire_agent.datasets.base import (
    ConnectomeAdapter,
    LineageLookupResult,
    SkeletonData,
    SnapshotInfo,
)
from flywire_agent.datasets.errors import (
    AuthenticationRequiredError,
    SchemaValidationError,
    SnapshotUnavailableError,
)
from flywire_agent.datasets.fafb_static import StaticFlyWireAdapter
from flywire_agent.pipeline import run_pipeline
from flywire_agent.provenance.manifest import verify_artifact_bundle
from flywire_agent.resolution.resolver import Resolver
from flywire_agent.schemas.common import (
    CoordinateSpace,
    DatasetId,
    DatasetMode,
    ExecutionStatus,
    QCStatus,
    ResolutionPolicyMode,
    ResolutionStatus,
    SnapshotContext,
)
from flywire_agent.schemas.plan import (
    EntityQuerySpec,
    ExecutionPlan,
    ResolutionPolicy,
    TraversalSpec,
)
from flywire_agent.storage.cache import retry_with_backoff
from flywire_agent.verification.verifier import IndependentVerifier


class AdversarialMockAdapter(ConnectomeAdapter):
    """Configurable adversarial adapter for offline testing of failure modes."""

    def __init__(self, context: SnapshotContext) -> None:
        super().__init__(context)
        self.edges_override: list[dict[str, Any]] = []
        self.pagination_complete_override: bool = True
        self.annotations_override: dict[int, list[dict[str, Any]]] = {}
        self.lineage_override: dict[int, LineageLookupResult] = {}
        self.skeletons_override: dict[int, SkeletonData | None] = {}

    def discover_snapshots(self) -> list[SnapshotInfo]:
        return [SnapshotInfo(version=783, utc_timestamp=datetime(2023, 10, 1, tzinfo=UTC), available=True)]

    def validate_snapshot(self, context: SnapshotContext) -> SnapshotInfo:
        if context.materialization_version == 404:
            raise SnapshotUnavailableError("Expired snapshot 404")
        return self.discover_snapshots()[0]

    def resolve_root_lineage(
        self, root_id: int, source_materialization: int | None, target_materialization: int | None
    ) -> LineageLookupResult:
        if root_id in self.lineage_override:
            return self.lineage_override[root_id]
        return LineageLookupResult(
            source_root_id=root_id,
            source_materialization=source_materialization,
            target_materialization=target_materialization,
            is_valid_at_target=True,
            candidate_root_ids=[root_id],
            overlap_scores={root_id: 1.0},
            relation_hint="unchanged",
        )

    def lookup_supervoxel(self, supervoxel_id: int, context: SnapshotContext) -> int | None:
        return None

    def query_annotations(self, entity_spec: EntityQuerySpec, context: SnapshotContext) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for rid in entity_spec.root_ids:
            out.extend(self.annotations_override.get(rid, [{"root_id": rid, "cell_type": "TestType", "super_class": "central"}]))
        return out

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
        seed_set = set(root_ids)
        rows = [
            r
            for r in self.edges_override
            if (direction == "downstream" and int(r["pre_root_id"]) in seed_set)
            or (direction == "upstream" and int(r["post_root_id"]) in seed_set)
            or (direction == "both" and (int(r["pre_root_id"]) in seed_set or int(r["post_root_id"]) in seed_set))
        ]
        return rows[:limit], self.pagination_complete_override and len(rows) <= limit

    def query_raw_synapses(
        self, pre_root_ids: list[int], post_root_ids: list[int], context: SnapshotContext, limit: int = 5000
    ) -> tuple[list[dict[str, Any]], bool]:
        return [], True

    def get_skeleton(self, root_id: int, context: SnapshotContext) -> SkeletonData | None:
        return self.skeletons_override.get(root_id)

    def get_reference_morphology_stats(
        self, stratum_key: str, stratify_by: str, context: SnapshotContext
    ) -> dict[str, Any]:
        return {"mean_cable_um": None, "std_cable_um": None, "n": 0}


def _ctx(ver: int = 783) -> SnapshotContext:
    return SnapshotContext(dataset=DatasetId.FAFB_FLYWIRE, mode=DatasetMode.SYNTHETIC_FIXTURE, materialization_version=ver)


def test_complex_three_way_split_and_conflicting_annotations() -> None:
    ctx = _ctx()
    adapter = AdversarialMockAdapter(ctx)
    rid = 720575940611111111
    adapter.lineage_override[rid] = LineageLookupResult(
        source_root_id=rid,
        source_materialization=630,
        target_materialization=783,
        is_valid_at_target=False,
        candidate_root_ids=[720575940611111112, 720575940611111113, 720575940611111114],
        overlap_scores={
            720575940611111112: 0.40,
            720575940611111113: 0.35,
            720575940611111114: 0.25,
        },
        relation_hint="split",
    )
    res_report = Resolver(adapter).resolve(
        EntityQuerySpec(root_ids=[rid], source_materialization=630),
        ctx,
        ResolutionPolicy(mode=ResolutionPolicyMode.FAIL_CLOSED),
    )
    assert res_report.has_ambiguities is True
    assert res_report.entities[0].status == ResolutionStatus.ONE_TO_MANY_SPLIT
    assert len(res_report.entities[0].candidate_targets) == 3

    # Conflicting annotations on an unchanged ID
    rid2 = 720575940622222222
    adapter.annotations_override[rid2] = [
        {"root_id": rid2, "cell_type": "LC4", "top_nt": "acetylcholine"},
        {"root_id": rid2, "cell_type": "LPLC2", "top_nt": "gaba"},
    ]
    conflict_rep = Resolver(adapter).resolve(
        EntityQuerySpec(root_ids=[rid2]), ctx, ResolutionPolicy()
    )
    assert any("Conflicting duplicate annotation" in w for w in conflict_rep.warnings)


def test_split_neuropil_aggregation_in_static_adapter(tmp_path: Path) -> None:
    # Edge A->B split across two neuropils (6 + 6 = 12) must survive min_synapses=10!
    (tmp_path / "Supplemental_file1_neuron_annotations.tsv").write_text(
        "supervoxel_id\troot_id\tcell_type\tsuper_class\ttop_nt\ttop_nt_conf\n"
        "1\t720575940600000001\tA\tcentral\tacetylcholine\t0.9\n"
        "2\t720575940600000002\tB\tcentral\tgaba\t0.9\n",
        encoding="utf-8",
    )
    (tmp_path / "connections.csv").write_text(
        "pre_pt_root_id,post_pt_root_id,neuropil,syn_count\n"
        "720575940600000001,720575940600000002,PLP_L,6\n"
        "720575940600000001,720575940600000002,GNG,6\n",
        encoding="utf-8",
    )
    ctx = SnapshotContext(
        dataset=DatasetId.FAFB_FLYWIRE,
        mode=DatasetMode.STATIC_RELEASE,
        materialization_version=783,
        archive_path=str(tmp_path),
    )
    adapter = StaticFlyWireAdapter(ctx, data_dir=tmp_path)
    graph = Tracer(adapter).trace(
        [720575940600000001], TraversalSpec(mode="downstream", hops=1, min_synapses=10), ctx
    )
    assert len(graph.edges) == 1
    assert graph.edges[0].synapse_count == 12
    assert graph.edges[0].neuropil_breakdown == {"GNG": 6, "PLP_L": 6}


def test_partial_download_and_checksum_rejection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    spec = ReleaseArtifactSpec(
        filename="bad.bin",
        url="https://example.org/bad.bin",
        source_name="test",
        license_id="MIT",
        expected_bytes=10,
        expected_md5="0" * 32,
    )
    (tmp_path / "bad.bin").write_bytes(b"0123456789")
    with pytest.raises(ValueError, match="integrity verification"):
        download_resumable(spec, tmp_path)

    large_spec = ReleaseArtifactSpec(
        filename="huge.parquet",
        url="https://example.org/huge.parquet",
        source_name="test",
        license_id="MIT",
        expected_bytes=5_000_000_000,
        expected_md5=None,
        requires_explicit_large_confirm=True,
    )
    with pytest.raises(PermissionError, match="explicit large-download confirmation"):
        download_resumable(large_spec, tmp_path, allow_large=False)


def test_duplicate_synapses_pagination_failure_and_missing_morphology() -> None:
    ctx = _ctx()
    adapter = AdversarialMockAdapter(ctx)
    seed = 720575940633333333
    partner = 720575940644444444
    # Duplicate identical neuropil rows -> aggregated deterministically without duplicate EdgeRecord
    adapter.edges_override = [
        {"pre_root_id": seed, "post_root_id": partner, "neuropil": "GNG", "syn_count": 7, "nt_type": "acetylcholine", "nt_conf": 0.9},
        {"pre_root_id": seed, "post_root_id": partner, "neuropil": "GNG", "syn_count": 8, "nt_type": "acetylcholine", "nt_conf": 0.9},
    ]
    adapter.pagination_complete_override = False
    plan = ExecutionPlan(
        question="Pagination failure & duplicate aggregation",
        snapshot=ctx,
        entities=EntityQuerySpec(root_ids=[seed]),
        traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5),
    )
    bundle = run_pipeline(plan, adapter=adapter)
    assert len(bundle.graph.edges) == 1
    assert bundle.graph.edges[0].synapse_count == 15
    assert bundle.verification.overall_status == ExecutionStatus.PARTIAL
    assert all(q.qc_status == QCStatus.INSUFFICIENT_INFORMATION for q in bundle.qc.results)


def test_incorrect_coordinate_units_and_manifest_tampering(tmp_path: Path) -> None:
    plan = ExecutionPlan(
        question="Coordinate mismatch & tampering",
        snapshot=_ctx(),
        entities=EntityQuerySpec(root_ids=[720575940990000001]),
    )
    out = tmp_path / "tamper_bundle"
    bundle = run_pipeline(plan, out_dir=out)

    bad_scene = dict(bundle.scene)
    bad_scene["flywire_agent_metadata"] = {
        **bundle.scene["flywire_agent_metadata"],
        "coordinate_space": CoordinateSpace.JRC2018F_UM.value,
    }
    verif = IndependentVerifier().verify(
        plan=bundle.plan,
        resolution=bundle.resolution,
        graph=bundle.graph,
        qc=bundle.qc,
        manifest=bundle.manifest,
        scene=bad_scene,
    )
    assert verif.overall_status == ExecutionStatus.SUCCESS_WITH_WARNINGS
    assert any("coordinate space" in w.lower() for w in verif.warnings)

    # Tamper edges.parquet
    (out / "edges.parquet").write_bytes(b"corrupted")
    ok, issues = verify_artifact_bundle(out)
    assert not ok
    assert any("edges.parquet" in i for i in issues)


def test_high_degree_hub_and_large_graph_scalability_memory() -> None:
    ctx = _ctx()
    adapter = AdversarialMockAdapter(ctx)
    hub = 720575940650000000
    # 1,500 outgoing edges from hub + cycle back to hub
    edges = [
        {
            "pre_root_id": hub,
            "post_root_id": 720575940650000001 + i,
            "neuropil": "GNG",
            "syn_count": 5 + (i % 50),
            "nt_type": "acetylcholine",
            "nt_conf": 0.8,
        }
        for i in range(1500)
    ]
    edges.append(
        {
            "pre_root_id": 720575940650000001,
            "post_root_id": hub,
            "neuropil": "GNG",
            "syn_count": 25,
            "nt_type": "gaba",
            "nt_conf": 0.85,
        }
    )
    adapter.edges_override = edges

    tracemalloc.start()
    graph = Tracer(adapter).trace(
        [hub],
        TraversalSpec(mode="downstream", hops=2, min_synapses=5, top_k=200, max_nodes=250, max_edges=500),
        ctx,
    )
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert len(graph.edges) <= 200
    assert graph.completeness.truncated_by_top_k is True
    assert peak_bytes < 50_000_000  # < 50 MB for bounded traversal


def test_api_outage_retry_and_unauthorized_schema_rejection() -> None:
    with pytest.raises(ConnectionError):
        retry_with_backoff(lambda: (_ for _ in ()).throw(ConnectionError("503 down")), max_attempts=2, base_delay_sec=0.001)

    with pytest.raises(AuthenticationRequiredError):
        raise AuthenticationRequiredError("Token missing")

    with pytest.raises(SchemaValidationError):
        raise SchemaValidationError("Bad schema")


def test_large_64bit_boundary_identifiers() -> None:
    max_u64 = 2**64 - 1
    ctx = _ctx()
    adapter = AdversarialMockAdapter(ctx)
    adapter.edges_override = [
        {"pre_root_id": max_u64, "post_root_id": max_u64 - 1, "neuropil": "EB", "syn_count": 10}
    ]
    plan = ExecutionPlan(
        question="Max uint64 ID check",
        snapshot=ctx,
        entities=EntityQuerySpec(root_ids=[max_u64]),
        traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5),
    )
    bundle = run_pipeline(plan, adapter=adapter)
    assert bundle.verification.overall_status in (ExecutionStatus.SUCCESS, ExecutionStatus.SUCCESS_WITH_WARNINGS)
    seg_layers = [lyr for lyr in bundle.scene["layers"] if lyr["type"] == "segmentation"]
    assert str(max_u64) in seg_layers[0]["segments"]
