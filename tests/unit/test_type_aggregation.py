"""Unit tests for cell-type-aggregated connectivity.

Covers aggregation mechanics on the synthetic fixture, a deterministic offline reproduction of the
distributed-weak-pathway gap (Known Limitation #5), independent-verifier detection of tampered
results, and an opt-in real v783 ``LPLC2 -> DNp01`` biological validation (skipped without data).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from flywire_agent.connectivity.tracer import Tracer
from flywire_agent.connectivity.type_aggregation import (
    CellTypeConnectivityAnalyzer,
    IndependentTypeAggregationVerifier,
)
from flywire_agent.datasets.base import create_adapter
from flywire_agent.schemas.common import (
    DatasetId,
    DatasetMode,
    ExecutionStatus,
    SnapshotContext,
)
from flywire_agent.schemas.plan import EntityQuerySpec, TraversalSpec, TypeAggregationSpec

GAP_FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "type_agg_gap"
REAL_CONN = Path("data/flywire_v783/proofread_connections_783.feather")


def _synthetic_ctx() -> SnapshotContext:
    return SnapshotContext(
        dataset=DatasetId.FAFB_FLYWIRE,
        mode=DatasetMode.SYNTHETIC_FIXTURE,
        materialization_version=783,
    )


def _static_ctx() -> SnapshotContext:
    return SnapshotContext(
        dataset=DatasetId.FAFB_FLYWIRE,
        mode=DatasetMode.STATIC_RELEASE,
        materialization_version=783,
    )


def test_synthetic_aggregation_matches_raw_edges_and_verifies() -> None:
    ctx = _synthetic_ctx()
    adapter = create_adapter(ctx)
    spec = TypeAggregationSpec(direction="downstream", min_type_total_synapses=1)
    result = CellTypeConnectivityAnalyzer(adapter).analyze(["LC4", "LPLC2"], spec, ctx)

    by_pair = {(e.pre_cell_type, e.post_cell_type): e for e in result.edges}
    # Synthetic LC4 -> DNp01 (48) and LPLC2 -> DNp01 (36) are single-pair type edges.
    assert by_pair[("LC4", "DNp01")].total_synapses == 48
    assert by_pair[("LPLC2", "DNp01")].total_synapses == 36
    assert by_pair[("LC4", "DNp01")].connected_pair_count == 1
    # Deterministic ordering by non-increasing total synapses.
    totals = [e.total_synapses for e in result.edges]
    assert totals == sorted(totals, reverse=True)

    verification = IndependentTypeAggregationVerifier().verify(
        adapter=adapter, result=result, spec=spec, context=ctx
    )
    assert verification.overall_status == ExecutionStatus.SUCCESS
    assert all(c.passed for c in verification.checks)


def test_offline_gap_fixture_type_aggregation_recovers_distributed_pathway() -> None:
    """Standard per-pair top_k drops AAA->BBB; type aggregation recovers it (Limitation #5)."""
    ctx = _static_ctx()
    adapter = create_adapter(ctx, static_dir=GAP_FIXTURE)
    aaa = sorted(
        {int(r["root_id"]) for r in adapter.query_annotations(EntityQuerySpec(cell_types=["AAA"]), ctx)}
    )
    bbb = {
        int(r["root_id"])
        for r in adapter.query_annotations(EntityQuerySpec(cell_types=["BBB"]), ctx)
    }

    # Standard the tracer with per-pair threshold+top_k drops the distributed AAA->BBB pairs.
    std = Tracer(adapter).trace(
        aaa, TraversalSpec(mode="downstream", hops=1, min_synapses=5, top_k=3), ctx
    )
    assert not any(e.post_root_id in bbb for e in std.edges)

    # cell-type aggregation recovers the full aggregated pathway.
    spec = TypeAggregationSpec(direction="downstream", min_type_total_synapses=5)
    result = CellTypeConnectivityAnalyzer(adapter).analyze(["AAA"], spec, ctx)
    by_pair = {(e.pre_cell_type, e.post_cell_type): e for e in result.edges}
    agg = by_pair[("AAA", "BBB")]
    assert agg.total_synapses == 24  # 6 pairs x 4 synapses
    assert agg.connected_pair_count == 6
    assert agg.max_single_pair_synapses == 4  # every individual pair is weak
    assert agg.distinct_pre_neurons == 3
    assert agg.distinct_post_neurons == 2
    assert agg.neuropil_breakdown == {"PVLP_L": 4, "PVLP_R": 20}
    assert agg.dominant_nt == "acetylcholine"

    verification = IndependentTypeAggregationVerifier().verify(
        adapter=adapter, result=result, spec=spec, context=ctx
    )
    assert verification.overall_status == ExecutionStatus.SUCCESS


def test_restrict_partner_cell_types_filters_to_target() -> None:
    ctx = _static_ctx()
    adapter = create_adapter(ctx, static_dir=GAP_FIXTURE)
    spec = TypeAggregationSpec(
        direction="downstream", min_type_total_synapses=1, restrict_partner_cell_types=["BBB"]
    )
    result = CellTypeConnectivityAnalyzer(adapter).analyze(["AAA"], spec, ctx)
    assert {(e.pre_cell_type, e.post_cell_type) for e in result.edges} == {("AAA", "BBB")}


def test_upstream_direction_aggregates_presynaptic_partners() -> None:
    ctx = _static_ctx()
    adapter = create_adapter(ctx, static_dir=GAP_FIXTURE)
    spec = TypeAggregationSpec(direction="upstream", min_type_total_synapses=1)
    result = CellTypeConnectivityAnalyzer(adapter).analyze(["BBB"], spec, ctx)
    by_pair = {(e.pre_cell_type, e.post_cell_type): e for e in result.edges}
    assert by_pair[("AAA", "BBB")].total_synapses == 24


def test_unresolved_seed_type_fails_closed() -> None:
    ctx = _static_ctx()
    adapter = create_adapter(ctx, static_dir=GAP_FIXTURE)
    spec = TypeAggregationSpec(direction="downstream")
    result = CellTypeConnectivityAnalyzer(adapter).analyze(["NONEXISTENT_TYPE"], spec, ctx)
    assert result.unresolved_seed_cell_types == ["NONEXISTENT_TYPE"]
    assert result.edges == []
    verification = IndependentTypeAggregationVerifier().verify(
        adapter=adapter, result=result, spec=spec, context=ctx
    )
    assert verification.overall_status == ExecutionStatus.FAILED


def test_independent_verifier_detects_tampered_total() -> None:
    ctx = _static_ctx()
    adapter = create_adapter(ctx, static_dir=GAP_FIXTURE)
    spec = TypeAggregationSpec(direction="downstream", min_type_total_synapses=1)
    result = CellTypeConnectivityAnalyzer(adapter).analyze(["AAA"], spec, ctx)
    # Corrupt a reported total; the decoupled verifier re-derives from source and must catch it.
    tampered = result.model_copy(deep=True)
    tampered.edges[0].total_synapses += 999
    verification = IndependentTypeAggregationVerifier().verify(
        adapter=adapter, result=tampered, spec=spec, context=ctx
    )
    assert verification.overall_status == ExecutionStatus.FAILED_VERIFICATION
    failed = {c.name for c in verification.checks if not c.passed}
    assert "type_aggregation_sum_consistency" in failed


def test_verifier_catches_a_bug_in_the_aggregation_code(monkeypatch: pytest.MonkeyPatch) -> None:
    """The recount must not reuse the code it checks, or a shared bug would pass."""
    from flywire_agent.connectivity import type_aggregation as ta

    original = ta._aggregate

    def double_counts(rows, label_map, spec):  # type: ignore[no-untyped-def]
        return original(rows + rows, label_map, spec)

    monkeypatch.setattr(ta, "_aggregate", double_counts)
    ctx = _static_ctx()
    adapter = create_adapter(ctx, static_dir=GAP_FIXTURE)
    spec = TypeAggregationSpec(min_type_total_synapses=1)
    result = CellTypeConnectivityAnalyzer(adapter).analyze(["AAA"], spec, ctx)
    report = IndependentTypeAggregationVerifier().verify(
        adapter=adapter, result=result, spec=spec, context=ctx
    )
    assert report.overall_status == ExecutionStatus.FAILED_VERIFICATION


@pytest.mark.skipif(
    not REAL_CONN.exists(),
    reason="Real v783 connectivity table not present; biological validation skipped.",
)
def test_real_v783_lplc2_to_dnp01_biological_validation() -> None:
    ctx = _static_ctx()
    adapter = create_adapter(ctx, static_dir=REAL_CONN.parent)
    spec = TypeAggregationSpec(
        direction="downstream",
        type_field="auto",
        min_type_total_synapses=1,
        restrict_partner_cell_types=["DNp01"],
    )
    result = CellTypeConnectivityAnalyzer(adapter).analyze(["LPLC2"], spec, ctx)
    edge = next(
        (e for e in result.edges if e.pre_cell_type == "LPLC2" and e.post_cell_type == "DNp01"),
        None,
    )
    assert edge is not None
    # Verified v783 values: 1080 synapses across 189 connected LPLC2->DNp01 cell pairs.
    assert edge.total_synapses == 1080
    assert edge.connected_pair_count == 189
    assert edge.max_single_pair_synapses == 16  # below standard per-pair top_k/min_synapses cutoff

    verification = IndependentTypeAggregationVerifier().verify(
        adapter=adapter, result=result, spec=spec, context=ctx
    )
    assert verification.overall_status == ExecutionStatus.SUCCESS

    # The standard per-neuron trace does NOT surface any LPLC2->DNp01 edge at defaults.
    lplc2 = sorted(result.resolved_seed_neurons)
    dnp01 = {
        int(r["root_id"])
        for r in adapter.query_annotations(EntityQuerySpec(cell_types=["DNp01"]), ctx)
    }
    std = Tracer(adapter).trace(
        lplc2,
        TraversalSpec(mode="downstream", hops=1, min_synapses=5, top_k=25, max_edges=20000),
        ctx,
    )
    assert not any(e.post_root_id in dnp01 for e in std.edges)
