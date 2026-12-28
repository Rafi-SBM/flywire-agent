"""Typed dataset adapter interface and factory."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from flywire_agent.datasets.registry import DatasetCapability, assert_dataset_supported
from flywire_agent.schemas.common import CoordinateMetadata, DatasetMode, SnapshotContext
from flywire_agent.schemas.plan import EntityQuerySpec
from flywire_agent.storage.cache import LocalCache, RateLimiter


@dataclass
class SnapshotInfo:
    version: int
    utc_timestamp: datetime
    release_tag: str | None = None
    available: bool = True
    notes: str = ""


@dataclass
class LineageLookupResult:
    source_root_id: int
    source_materialization: int | None
    target_materialization: int | None
    is_valid_at_target: bool
    candidate_root_ids: list[int] = field(default_factory=list)
    overlap_scores: dict[int, float] = field(default_factory=dict)
    shared_l2_counts: dict[int, int] = field(default_factory=dict)
    total_source_l2_count: int | None = None
    lineage_events: list[str] = field(default_factory=list)
    relation_hint: str = "unknown"  # unchanged | merge | split | missing | unavailable
    snapshot_unavailable: bool = False


@dataclass
class SkeletonData:
    root_id: int
    nodes: list[dict[str, Any]]  # node_id, parent_id, x, y, z, radius
    coordinate_units: str = "um"
    has_soma: bool = False
    soma_node_id: int | None = None
    proofreading_status: str | None = None
    synapse_positions_um: list[tuple[float, float, float]] = field(default_factory=list)


class ConnectomeAdapter(ABC):
    """Typed read-only interface across static, historical, live CAVE, and synthetic connectomes."""

    def __init__(
        self,
        context: SnapshotContext,
        *,
        cache: LocalCache | None = None,
        rate_limiter: RateLimiter | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        self.capability: DatasetCapability = assert_dataset_supported(context.dataset, context.mode)
        self.context = context
        self.cache = cache
        self.rate_limiter = rate_limiter
        self.timeout_seconds = timeout_seconds
        self._request_log: list[dict[str, Any]] = []

    def log_request(self, operation: str, details: dict[str, Any]) -> None:
        self._request_log.append({"operation": operation, **details})

    def get_request_log(self) -> list[dict[str, Any]]:
        return list(self._request_log)

    def clear_request_log(self) -> None:
        self._request_log.clear()

    def get_coordinate_metadata(self) -> CoordinateMetadata:
        return self.capability.coordinate_metadata

    def active_capabilities(self) -> dict[str, bool]:
        """Report capabilities actually available in the active mode/loaded files."""
        return {
            "synapses": self.capability.supports_synapses,
            "cleft_scores": self.capability.supports_cleft_scores,
            "neurotransmitters": self.capability.supports_neurotransmitters,
            "skeletons": self.capability.supports_skeletons,
            "lineage": self.capability.supports_lineage,
        }

    @abstractmethod
    def discover_snapshots(self) -> list[SnapshotInfo]:
        """List known/available materialization snapshots for this adapter."""

    @abstractmethod
    def validate_snapshot(self, context: SnapshotContext) -> SnapshotInfo:
        """Verify the requested snapshot exists and return its exact metadata; never fall back."""

    @abstractmethod
    def resolve_root_lineage(
        self,
        root_id: int,
        source_materialization: int | None,
        target_materialization: int | None,
    ) -> LineageLookupResult:
        """Inspect lineage / supervoxel overlap from source to target materialization."""

    @abstractmethod
    def lookup_supervoxel(
        self,
        supervoxel_id: int,
        context: SnapshotContext,
    ) -> int | None:
        """Map an atomic supervoxel ID to its root ID at the exact snapshot context."""

    @abstractmethod
    def query_annotations(
        self,
        entity_spec: EntityQuerySpec,
        context: SnapshotContext,
    ) -> list[dict[str, Any]]:
        """Retrieve neuron annotation rows matching selectors at the snapshot."""

    @abstractmethod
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
        """Return (edge_rows, pagination_complete) strictly bounded by limit."""

    @abstractmethod
    def query_raw_synapses(
        self,
        pre_root_ids: list[int],
        post_root_ids: list[int],
        context: SnapshotContext,
        limit: int = 5000,
    ) -> tuple[list[dict[str, Any]], bool]:
        """Return individual chemical synapse records (distinct from aggregated edges)."""

    @abstractmethod
    def get_skeleton(self, root_id: int, context: SnapshotContext) -> SkeletonData | None:
        """Retrieve neuron skeleton geometry and metadata."""

    @abstractmethod
    def get_reference_morphology_stats(
        self,
        stratum_key: str,
        stratify_by: str,
        context: SnapshotContext,
    ) -> dict[str, Any]:
        """Return empirical or reference cable-length/branching statistics for stratification."""


def create_adapter(
    context: SnapshotContext,
    *,
    static_dir: Path | str | None = None,
    cache_dir: Path | str | None = None,
    timeout_seconds: float = 30.0,
) -> ConnectomeAdapter:
    """Instantiate the exact adapter for the snapshot context without silent mode fallback."""
    cache = LocalCache(cache_dir) if cache_dir else None
    if context.mode == DatasetMode.SYNTHETIC_FIXTURE:
        from flywire_agent.datasets.synthetic import SyntheticFlyWireAdapter

        return SyntheticFlyWireAdapter(context, cache=cache, timeout_seconds=timeout_seconds)
    if context.mode == DatasetMode.STATIC_RELEASE:
        from flywire_agent.datasets.fafb_static import StaticFlyWireAdapter

        data_dir = Path(static_dir or context.archive_path or "data/flywire_v783")
        return StaticFlyWireAdapter(
            context, data_dir=data_dir, cache=cache, timeout_seconds=timeout_seconds
        )
    if context.mode in (DatasetMode.HISTORICAL_SNAPSHOT, DatasetMode.LIVE_CAVE):
        from flywire_agent.datasets.fafb_cave import CaveFlyWireAdapter

        return CaveFlyWireAdapter(context, cache=cache, timeout_seconds=timeout_seconds)
    raise ValueError(f"Unsupported mode: {context.mode}")
