"""Opt-in live CAVE biological integration tests (skipped cleanly when no token)."""

from __future__ import annotations

import pytest

from flywire_agent.datasets.base import create_adapter
from flywire_agent.datasets.fafb_cave import has_cave_token
from flywire_agent.schemas.common import DatasetId, DatasetMode, SnapshotContext


@pytest.mark.live
@pytest.mark.skipif(not has_cave_token(), reason="Live CAVE token not configured locally.")
def test_live_cave_discover_snapshots() -> None:
    ctx = SnapshotContext(
        dataset=DatasetId.FAFB_FLYWIRE,
        mode=DatasetMode.LIVE_CAVE,
    )
    adapter = create_adapter(ctx)
    snaps = adapter.discover_snapshots()
    assert len(snaps) > 0
    assert any(s.version == 783 for s in snaps)
