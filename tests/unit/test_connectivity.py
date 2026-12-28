"""Unit tests for the tracer (multi-hop, cycles, filters, common partners, completeness)."""

from __future__ import annotations

from flywire_agent.connectivity.tracer import Tracer
from flywire_agent.datasets.base import create_adapter
from flywire_agent.schemas.common import DatasetId, DatasetMode, SnapshotContext
from flywire_agent.schemas.plan import TraversalSpec


def _ctx() -> SnapshotContext:
    return SnapshotContext(
        dataset=DatasetId.FAFB_FLYWIRE,
        mode=DatasetMode.SYNTHETIC_FIXTURE,
        materialization_version=783,
    )


def test_multihop_cycle_and_no_duplicate_edges() -> None:
    ctx = _ctx()
    tracer = Tracer(create_adapter(ctx))
    # EPG (..007) <-> PEN_a (..008) forms a 2-cycle
    res = tracer.trace([720575940990000007], TraversalSpec(mode="downstream", hops=3, min_synapses=5), ctx)
    pairs = [(e.pre_root_id, e.post_root_id) for e in res.edges]
    assert len(pairs) == len(set(pairs))
    assert (720575940990000007, 720575940990000008) in pairs
    assert (720575940990000008, 720575940990000007) in pairs


def test_common_partners_and_shortest_paths() -> None:
    ctx = _ctx()
    tracer = Tracer(create_adapter(ctx))
    common = tracer.trace(
        [720575940990000001, 720575940990000002],
        TraversalSpec(mode="common_partners", min_synapses=10),
        ctx,
    )
    assert common.common_partners == [720575940990000003]

    paths = tracer.trace(
        [720575940990000001],
        TraversalSpec(mode="shortest_paths", hops=2, min_synapses=5, target_root_ids=[720575940990000003]),
        ctx,
    )
    assert [720575940990000001, 720575940990000003] in paths.shortest_paths


def test_truncation_metadata_and_empty_disambiguation() -> None:
    ctx = _ctx()
    tracer = Tracer(create_adapter(ctx))
    trunc = tracer.trace(
        [720575940990000001],
        TraversalSpec(mode="downstream", hops=1, min_synapses=5, top_k=1),
        ctx,
    )
    assert trunc.completeness.truncated_by_top_k is True
    assert trunc.completeness.returned_edges == 1

    empty = tracer.trace(
        [720575940990000011],
        TraversalSpec(mode="downstream", hops=1, min_synapses=5),
        ctx,
    )
    assert len(empty.edges) == 0
    assert empty.completeness.empty_result_reason == "no_edges_matched_filters_or_zero_connectivity_in_snapshot"
