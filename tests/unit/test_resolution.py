"""Unit tests for the resolver (splits, merges, stale IDs, duplicates, unavailable snapshots)."""

from __future__ import annotations

from flywire_agent.datasets.base import create_adapter
from flywire_agent.resolution.resolver import Resolver
from flywire_agent.schemas.common import (
    DatasetId,
    DatasetMode,
    ResolutionPolicyMode,
    ResolutionStatus,
    SnapshotContext,
)
from flywire_agent.schemas.plan import EntityQuerySpec, ResolutionPolicy


def _ctx(version: int = 783) -> SnapshotContext:
    return SnapshotContext(
        dataset=DatasetId.FAFB_FLYWIRE,
        mode=DatasetMode.SYNTHETIC_FIXTURE,
        materialization_version=version,
    )


def test_resolve_unchanged_and_merge_and_duplicates() -> None:
    ctx = _ctx(783)
    adapter = create_adapter(ctx)
    resolver = Resolver(adapter)
    report = resolver.resolve(
        EntityQuerySpec(
            root_ids=[720575940990000001, 720575940990630003, 720575940990000001],
            source_materialization=630,
        ),
        ctx,
        ResolutionPolicy(mode=ResolutionPolicyMode.FAIL_CLOSED),
    )
    assert len(report.entities) == 2
    assert any("Duplicate" in w for w in report.warnings)
    assert report.entities[0].status == ResolutionStatus.UNCHANGED
    assert report.entities[1].status == ResolutionStatus.MANY_TO_ONE_MERGE
    assert report.entities[1].resolved_root_id == 720575940990000003


def test_resolve_split_fails_closed_by_default() -> None:
    ctx = _ctx(783)
    adapter = create_adapter(ctx)
    resolver = Resolver(adapter)
    report = resolver.resolve(
        EntityQuerySpec(root_ids=[720575940990630010, 720575940990630020], source_materialization=630),
        ctx,
        ResolutionPolicy(),  # default FAIL_CLOSED
    )
    assert report.has_ambiguities is True
    for ent in report.entities:
        assert ent.status == ResolutionStatus.ONE_TO_MANY_SPLIT
        assert ent.resolved_root_id is None
        assert len(ent.candidate_targets) == 2


def test_resolve_asymmetric_split_with_explicit_diagnostic_policy() -> None:
    ctx = _ctx(783)
    adapter = create_adapter(ctx)
    resolver = Resolver(adapter)
    report = resolver.resolve(
        EntityQuerySpec(root_ids=[720575940990630020], source_materialization=630),
        ctx,
        ResolutionPolicy(
            mode=ResolutionPolicyMode.LARGEST_L2_DIAGNOSTIC,
            allow_one_to_many_auto_select=True,
            min_l2_overlap=0.90,
        ),
    )
    assert report.entities[0].resolved_root_id == 720575940990000007
    assert "Diagnostic override" in (report.entities[0].ambiguity_reason or "")


def test_resolve_unavailable_snapshot_fails_closed() -> None:
    ctx = _ctx(500)
    adapter = create_adapter(ctx)
    resolver = Resolver(adapter)
    report = resolver.resolve(
        EntityQuerySpec(root_ids=[720575940990000001]),
        ctx,
        ResolutionPolicy(),
    )
    assert report.has_failures is True
    assert report.entities[0].status == ResolutionStatus.SNAPSHOT_UNAVAILABLE
    assert report.entities[0].resolved_root_id is None
