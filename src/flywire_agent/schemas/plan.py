"""Typed execution plan and query filter schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from flywire_agent.schemas.common import (
    CoordinateSpace,
    LosslessSegmentId,
    ResolutionPolicyMode,
    SnapshotContext,
    parse_segment_id,
)


class SpatialQuery(BaseModel):
    """Spatial coordinate query with explicit coordinate space and search radius."""

    model_config = ConfigDict(extra="forbid")

    x: float
    y: float
    z: float
    space: CoordinateSpace
    radius_um: float = Field(default=5.0, gt=0.0, le=500.0)


class EntityQuerySpec(BaseModel):
    """Typed entity selector supporting multiple biological and segmentation entry points."""

    model_config = ConfigDict(extra="forbid")

    root_ids: list[LosslessSegmentId] = Field(default_factory=list)
    supervoxel_ids: list[LosslessSegmentId] = Field(default_factory=list)
    cell_types: list[str] = Field(default_factory=list)
    hemibrain_types: list[str] = Field(default_factory=list)
    annotation_filters: dict[str, str] = Field(default_factory=dict)
    dataset_identifiers: list[str] = Field(default_factory=list)
    coordinates: list[SpatialQuery] = Field(default_factory=list)
    source_materialization: int | None = None

    @field_validator("root_ids", "supervoxel_ids", mode="before")
    @classmethod
    def _validate_ids(cls, values: list[int | str]) -> list[int]:
        return [parse_segment_id(v) for v in values]

    @model_validator(mode="after")
    def _require_at_least_one_selector(self) -> EntityQuerySpec:
        if not (
            self.root_ids
            or self.supervoxel_ids
            or self.cell_types
            or self.hemibrain_types
            or self.annotation_filters
            or self.dataset_identifiers
            or self.coordinates
        ):
            raise ValueError("EntityQuerySpec must specify at least one entity selector.")
        return self


class ResolutionPolicy(BaseModel):
    """Explicit identifier reconciliation policy across evolving materializations."""

    model_config = ConfigDict(extra="forbid")

    mode: ResolutionPolicyMode = ResolutionPolicyMode.FAIL_CLOSED
    min_l2_overlap: float = Field(default=0.80, ge=0.0, le=1.0)
    allow_many_to_one_merge: bool = True
    allow_one_to_many_auto_select: bool = False
    require_exact_snapshot_if_historical: bool = True


class TraversalSpec(BaseModel):
    """Typed multi-hop connectivity traversal specification."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["downstream", "upstream", "both", "common_partners", "shortest_paths"] = (
        "downstream"
    )
    hops: int = Field(default=1, ge=1, le=4)
    min_synapses: int = Field(default=5, ge=1)
    min_cleft_score: float | None = Field(default=None, ge=0.0)
    neuropils: list[str] = Field(default_factory=list)
    neurotransmitters: list[str] = Field(default_factory=list)
    min_nt_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    partner_cell_types: list[str] = Field(default_factory=list)
    top_k: int = Field(default=25, ge=1, le=500)
    max_nodes: int = Field(default=250, ge=1, le=5000)
    max_edges: int = Field(default=1000, ge=1, le=20000)
    target_root_ids: list[LosslessSegmentId] = Field(default_factory=list)
    target_cell_types: list[str] = Field(default_factory=list)
    include_raw_synapses: bool = False

    @field_validator("target_root_ids", mode="before")
    @classmethod
    def _validate_targets(cls, values: list[int | str]) -> list[int]:
        return [parse_segment_id(v) for v in values]


class TypeAggregationSpec(BaseModel):
    """Cell-type-aggregated connectivity specification.

    Unlike ``TraversalSpec``, which ranks and truncates individual ``root_id`` pairs with a
    per-pair ``top_k``, this specification keeps every connected pair above ``min_pair_synapses``
    (default ``1``) and applies thresholding/ranking only at the *type-to-type* level. This closes
    the distributed-weak-pathway gap (e.g. ``LPLC2 -> DNp01``, a few synapses per individual cell
    pair) that per-pair ``top_k`` pruning silently drops.
    """

    model_config = ConfigDict(extra="forbid")

    direction: Literal["downstream", "upstream"] = "downstream"
    type_field: Literal["cell_type", "hemibrain_type", "auto"] = Field(
        default="auto",
        description=(
            "Annotation field used to label neurons. 'auto' coalesces cell_type then "
            "hemibrain_type (v783 labels some types, e.g. LPLC2, only under hemibrain_type)."
        ),
    )
    min_pair_synapses: int = Field(
        default=1,
        ge=1,
        description="Per-pair synapse floor. Keep at 1 to preserve distributed weak pairs.",
    )
    min_type_total_synapses: int = Field(
        default=5,
        ge=1,
        description="Minimum type-to-type aggregated synapse count to report an edge.",
    )
    top_k_types: int = Field(default=50, ge=1, le=5000)
    max_seed_neurons: int = Field(default=5000, ge=1, le=100000)
    max_underlying_pairs: int = Field(default=500000, ge=1, le=10000000)
    restrict_partner_cell_types: list[str] = Field(default_factory=list)
    neuropils: list[str] = Field(default_factory=list)
    neurotransmitters: list[str] = Field(default_factory=list)
    group_unannotated_as: str = Field(default="UNANNOTATED", min_length=1)


class QCConfig(BaseModel):
    """Morphological QC configuration with cell-type/superclass stratification."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    stratify_by: Literal["cell_type", "super_class", "global"] = "super_class"
    min_cable_length_um: float | None = Field(default=None, gt=0.0)
    max_connected_components: int = Field(default=1, ge=1)
    max_suspicious_terminal_fraction: float = Field(default=0.35, ge=0.0, le=1.0)
    require_soma_for_intrinsic_central: bool = True


class ExecutionPlan(BaseModel):
    """Canonical typed execution plan separating planning from deterministic execution."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1.0.0"
    question: str = Field(min_length=1, max_length=2000)
    snapshot: SnapshotContext
    target_snapshot: SnapshotContext | None = None
    entities: EntityQuerySpec
    resolution_policy: ResolutionPolicy = Field(default_factory=ResolutionPolicy)
    traversal: TraversalSpec = Field(default_factory=TraversalSpec)
    qc: QCConfig = Field(default_factory=QCConfig)
    render_scene: bool = True
    random_seed: int = 0
