"""Integration tests for full pipeline, artifact bundle integrity, replay, and outage/auth handling."""

from __future__ import annotations

from pathlib import Path

import pytest

from flywire_agent.datasets.base import create_adapter
from flywire_agent.datasets.errors import AuthenticationRequiredError, SnapshotUnavailableError
from flywire_agent.pipeline import replay_bundle, run_pipeline
from flywire_agent.provenance.manifest import verify_artifact_bundle
from flywire_agent.schemas.common import DatasetId, DatasetMode, ExecutionStatus, SnapshotContext
from flywire_agent.schemas.plan import EntityQuerySpec, ExecutionPlan, TraversalSpec


def test_full_pipeline_bundle_write_verify_and_replay(tmp_path: Path) -> None:
    plan = ExecutionPlan(
        question="Trace LC4 downstream to DNp01",
        snapshot=SnapshotContext(
            dataset=DatasetId.FAFB_FLYWIRE,
            mode=DatasetMode.SYNTHETIC_FIXTURE,
            materialization_version=783,
        ),
        entities=EntityQuerySpec(root_ids=[720575940990000001]),
        traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5),
        random_seed=42,
    )
    bundle_dir = tmp_path / "run_1"
    bundle = run_pipeline(plan, out_dir=bundle_dir, run_id="test_run_001")
    assert bundle.verification.overall_status == ExecutionStatus.SUCCESS

    ok, issues = verify_artifact_bundle(bundle_dir)
    assert ok and issues == []
    for fname in (
        "manifest.json",
        "plan.json",
        "entities.parquet",
        "edges.parquet",
        "qc-report.json",
        "verification.json",
        "report.md",
        "scene.json",
    ):
        assert (bundle_dir / fname).exists()

    # Deterministic replay
    replayed, diff = replay_bundle(bundle_dir, out_dir=tmp_path / "run_replay")
    assert diff["exact_edge_match"] is True
    assert replayed.manifest.is_replay is True
    assert replayed.manifest.is_migration is False

    # Tamper detection
    (bundle_dir / "report.md").write_text("tampered", encoding="utf-8")
    ok_after, issues_after = verify_artifact_bundle(bundle_dir)
    assert not ok_after
    assert any("report.md" in msg for msg in issues_after)


def test_cave_auth_failure_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CAVE_TOKEN", raising=False)
    monkeypatch.delenv("FLYWIRE_API_TOKEN", raising=False)
    monkeypatch.setattr("flywire_agent.datasets.fafb_cave.Path.home", lambda: Path("/nonexistent_home"))
    ctx = SnapshotContext(
        dataset=DatasetId.FAFB_FLYWIRE,
        mode=DatasetMode.LIVE_CAVE,
        materialization_version=783,
    )
    adapter = create_adapter(ctx)
    with pytest.raises(AuthenticationRequiredError):
        adapter.discover_snapshots()


def test_historical_snapshot_unavailable_never_falls_back() -> None:
    ctx = SnapshotContext(
        dataset=DatasetId.FAFB_FLYWIRE,
        mode=DatasetMode.SYNTHETIC_FIXTURE,
        materialization_version=500,
    )
    adapter = create_adapter(ctx)
    with pytest.raises(SnapshotUnavailableError):
        adapter.validate_snapshot(ctx)


def test_saved_runs_in_the_repository_still_verify() -> None:
    """Editing a saved report by hand breaks its recorded hash. This has happened once."""
    root = Path(__file__).resolve().parents[2] / "experiments" / "results"
    bundles = [m.parent for m in root.rglob("manifest.json")]
    assert bundles
    for bundle in bundles:
        ok, issues = verify_artifact_bundle(bundle)
        assert ok, f"{bundle.name}: {issues}"
