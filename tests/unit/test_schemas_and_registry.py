"""Unit tests for schemas, lossless IDs, dataset registry, and anti-fallback guards."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from flywire_agent.datasets.errors import UnsupportedDatasetError
from flywire_agent.datasets.registry import (
    assert_dataset_supported,
    list_dataset_capabilities,
)
from flywire_agent.schemas.common import (
    DatasetId,
    DatasetMode,
    SnapshotContext,
    parse_segment_id,
)
from flywire_agent.schemas.plan import EntityQuerySpec, ExecutionPlan


def test_lossless_64bit_segment_id_serialization() -> None:
    # 720575940628857210 > Number.MAX_SAFE_INTEGER (9007199254740991)
    rid = 720575940628857210
    assert rid > 9007199254740991
    plan = ExecutionPlan(
        question="Test lossless 64-bit ID",
        snapshot=SnapshotContext(dataset=DatasetId.FAFB_FLYWIRE, mode=DatasetMode.SYNTHETIC_FIXTURE),
        entities=EntityQuerySpec(root_ids=[rid]),
    )
    dumped = json.loads(plan.model_dump_json())
    assert dumped["entities"]["root_ids"] == ["720575940628857210"]
    assert isinstance(dumped["entities"]["root_ids"][0], str)


@pytest.mark.parametrize("bad_id", [0, -1, 2**64, "abc", True, False])
def test_invalid_segment_ids_rejected(bad_id: object) -> None:
    with pytest.raises(ValueError):
        parse_segment_id(bad_id)  # type: ignore[arg-type]


def test_silent_fallback_prohibited() -> None:
    with pytest.raises(ValidationError, match="Silent fallback"):
        SnapshotContext(allow_fallback_to_latest=True)


def test_unsupported_datasets_fail_closed() -> None:
    caps = list_dataset_capabilities()
    assert len(caps) == 5
    for ds in (DatasetId.BANC, DatasetId.FANC, DatasetId.MALECNS, DatasetId.MICRONS):
        with pytest.raises(UnsupportedDatasetError):
            assert_dataset_supported(ds, DatasetMode.LIVE_CAVE)
