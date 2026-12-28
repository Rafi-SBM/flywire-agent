"""Hypothesis property-based tests for invariants and determinism."""

from __future__ import annotations

import json

from hypothesis import given, settings
from hypothesis import strategies as st

from flywire_agent.pipeline import run_pipeline
from flywire_agent.schemas.common import DatasetId, DatasetMode, SnapshotContext, parse_segment_id
from flywire_agent.schemas.plan import EntityQuerySpec, ExecutionPlan, TraversalSpec
from flywire_agent.storage.cache import canonical_json_dumps


@given(seg_id=st.integers(min_value=1, max_value=2**64 - 1))
def test_segment_id_lossless_json_roundtrip(seg_id: int) -> None:
    parsed = parse_segment_id(seg_id)
    assert parsed == seg_id
    plan = ExecutionPlan(
        question="Property lossless ID check",
        snapshot=SnapshotContext(dataset=DatasetId.FAFB_FLYWIRE, mode=DatasetMode.SYNTHETIC_FIXTURE),
        entities=EntityQuerySpec(root_ids=[parsed]),
    )
    raw = json.loads(plan.model_dump_json())
    assert raw["entities"]["root_ids"] == [str(seg_id)]
    assert parse_segment_id(raw["entities"]["root_ids"][0]) == seg_id


@given(a=st.integers(), b=st.text(), c=st.booleans())
def test_canonical_json_key_order_invariant(a: int, b: str, c: bool) -> None:
    d1 = {"z": a, "a": b, "m": c}
    d2 = {"m": c, "z": a, "a": b}
    assert canonical_json_dumps(d1) == canonical_json_dumps(d2)


@settings(max_examples=10, deadline=None)
@given(
    seed_subset=st.lists(
        st.sampled_from(
            [
                720575940990000001,
                720575940990000002,
                720575940990000003,
                720575940990000005,
                720575940990000007,
            ]
        ),
        min_size=1,
        max_size=3,
    ),
    min_syn=st.integers(min_value=1, max_value=40),
)
def test_pipeline_order_invariance_and_determinism(seed_subset: list[int], min_syn: int) -> None:
    p1 = ExecutionPlan(
        question="Determinism property",
        snapshot=SnapshotContext(
            dataset=DatasetId.FAFB_FLYWIRE,
            mode=DatasetMode.SYNTHETIC_FIXTURE,
            materialization_version=783,
        ),
        entities=EntityQuerySpec(root_ids=seed_subset),
        traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=min_syn),
    )
    p2 = ExecutionPlan(
        question="Determinism property",
        snapshot=SnapshotContext(
            dataset=DatasetId.FAFB_FLYWIRE,
            mode=DatasetMode.SYNTHETIC_FIXTURE,
            materialization_version=783,
        ),
        entities=EntityQuerySpec(root_ids=list(reversed(seed_subset))),
        traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=min_syn),
    )
    b1 = run_pipeline(p1)
    b2 = run_pipeline(p2)
    assert [(e.pre_root_id, e.post_root_id, e.synapse_count) for e in b1.graph.edges] == [
        (e.pre_root_id, e.post_root_id, e.synapse_count) for e in b2.graph.edges
    ]
    assert b1.verification.overall_status == b2.verification.overall_status
