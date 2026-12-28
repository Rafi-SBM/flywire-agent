"""Common enums, lossless identifier types, and snapshot context models."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, field_validator


def parse_segment_id(value: int | str) -> int:
    """Validate a positive 64-bit connectome segment/root/supervoxel identifier."""
    if isinstance(value, bool):
        raise ValueError("Boolean is not a valid segment ID.")
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped.isdigit():
            raise ValueError(f"Invalid segment ID string: {value!r}")
        parsed = int(stripped)
    elif isinstance(value, int):
        parsed = value
    else:
        raise ValueError(f"Unsupported segment ID type: {type(value).__name__}")
    if parsed <= 0 or parsed >= 2**64:
        raise ValueError(f"Segment ID out of uint64 positive range: {parsed}")
    return parsed


LosslessSegmentId = Annotated[
    int,
    PlainSerializer(lambda v: str(v), return_type=str, when_used="json"),
]


class DatasetId(StrEnum):
    FAFB_FLYWIRE = "fafb_flywire"
    BANC = "banc"
    FANC = "fanc"
    MALECNS = "malecns"
    MICRONS = "microns"


class DatasetMode(StrEnum):
    STATIC_RELEASE = "static_release"
    HISTORICAL_SNAPSHOT = "historical_snapshot"
    LIVE_CAVE = "live_cave"
    SYNTHETIC_FIXTURE = "synthetic_fixture"


class ResolutionStatus(StrEnum):
    UNCHANGED = "unchanged"
    UNIQUELY_RESOLVED = "uniquely_resolved"
    ONE_TO_MANY_SPLIT = "one_to_many_split"
    MANY_TO_ONE_MERGE = "many_to_one_merge"
    AMBIGUOUS = "ambiguous"
    UNRESOLVED = "unresolved"
    INVALID = "invalid"
    UNSUPPORTED = "unsupported"
    SNAPSHOT_UNAVAILABLE = "snapshot_unavailable"


class ResolutionPolicyMode(StrEnum):
    FAIL_CLOSED = "fail_closed"
    QUARANTINE_WITH_CANDIDATES = "quarantine_with_candidates"
    LARGEST_L2_DIAGNOSTIC = "largest_l2_diagnostic"


class QCStatus(StrEnum):
    PASSED = "passed"
    VERIFIED_SEGMENTATION_ISSUE = "verified_segmentation_issue"
    SUSPECTED_MORPHOLOGICAL_ANOMALY = "suspected_morphological_anomaly"
    INSUFFICIENT_INFORMATION = "insufficient_information"
    STRUCTURALLY_UNUSUAL_VALID = "structurally_unusual_valid"
    HUMAN_REVIEW_REQUIRED = "human_review_required"


class ExecutionStatus(StrEnum):
    SUCCESS = "SUCCESS"
    SUCCESS_WITH_WARNINGS = "SUCCESS_WITH_WARNINGS"
    AMBIGUOUS = "AMBIGUOUS"
    PARTIAL = "PARTIAL"
    UNAVAILABLE = "UNAVAILABLE"
    FAILED_VERIFICATION = "FAILED_VERIFICATION"
    FAILED = "FAILED"


class CoordinateSpace(StrEnum):
    FAFB14_1_VOXEL_4X4X40NM = "fafb14_1_voxel_4x4x40nm"
    FAFB14_1_NM = "fafb14_1_nm"
    FAFB14_1_UM = "fafb14_1_um"
    JRC2018F_UM = "jrc2018f_um"
    SYNTHETIC_UM = "synthetic_um"


class CoordinateMetadata(BaseModel):
    """Explicit coordinate space, resolution, and units."""

    model_config = ConfigDict(extra="forbid")

    space: CoordinateSpace
    units: str = Field(description="Physical or voxel unit (e.g., 'voxel_4x4x40nm', 'nm', 'um').")
    voxel_size_nm: tuple[float, float, float] | None = Field(
        default=None,
        description="Voxel dimensions in nanometres (x, y, z) when space is voxel-based.",
    )
    template_space: str | None = Field(
        default=None,
        description="Registered anatomical template space if transformed.",
    )


class SnapshotContext(BaseModel):
    """Immutable dataset and materialization context carried across all pipeline stages."""

    model_config = ConfigDict(extra="forbid")

    dataset: DatasetId = DatasetId.FAFB_FLYWIRE
    datastack: str = "flywire_fafb_production"
    mode: DatasetMode = DatasetMode.SYNTHETIC_FIXTURE
    materialization_version: int | None = None
    utc_timestamp: datetime | None = None
    release_tag: str | None = None
    annotation_table: str = "neuron_annotations"
    synapse_table: str = "synapses_nt_v1"
    table_versions: dict[str, Any] = Field(default_factory=dict)
    is_replay: bool = False
    is_migration: bool = False
    archive_path: str | None = None
    allow_fallback_to_latest: bool = False

    @field_validator("utc_timestamp", mode="before")
    @classmethod
    def _ensure_utc(cls, value: Any) -> datetime | None:
        if value is None:
            return None
        if isinstance(value, str):
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        elif isinstance(value, datetime):
            dt = value
        else:
            raise ValueError(f"Invalid timestamp: {value!r}")
        if dt.tzinfo is None:
            return dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)

    @field_validator("allow_fallback_to_latest")
    @classmethod
    def _forbid_silent_fallback(cls, value: bool) -> bool:
        if value:
            raise ValueError(
                "Silent fallback from historical snapshot to latest snapshot is prohibited."
            )
        return value
