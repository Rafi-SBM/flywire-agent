"""Typed result schemas for resolution, connectivity, QC, verification, and provenance."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from flywire_agent.schemas.common import (
    CoordinateMetadata,
    DatasetId,
    DatasetMode,
    ExecutionStatus,
    LosslessSegmentId,
    QCStatus,
    ResolutionStatus,
)
from flywire_agent.schemas.plan import ExecutionPlan


class CandidateMapping(BaseModel):
    """Candidate target root ID with quantitative overlap/lineage support."""

    model_config = ConfigDict(extra="forbid")

    candidate_root_id: LosslessSegmentId
    overlap_score: float = Field(ge=0.0, le=1.0)
    shared_l2_count: int | None = None
    total_source_l2_count: int | None = None
    lineage_relation: str = "unknown"


class ResolvedEntity(BaseModel):
    """Full provenance record for a single resolved biological/segmentation entity."""

    model_config = ConfigDict(extra="forbid")

    dataset: DatasetId
    source_materialization: int | None = None
    target_materialization: int | None = None
    original_input: str
    input_kind: str
    original_root_id: LosslessSegmentId | None = None
    resolved_root_id: LosslessSegmentId | None = None
    candidate_targets: list[CandidateMapping] = Field(default_factory=list)
    lineage_evidence: list[str] = Field(default_factory=list)
    mapping_method: str
    mapping_confidence: float = Field(ge=0.0, le=1.0)
    status: ResolutionStatus
    ambiguity_reason: str | None = None
    cell_type: str | None = None
    super_class: str | None = None
    top_nt: str | None = None
    top_nt_conf: float | None = None
    annotation_status: str | None = None


class ResolutionReport(BaseModel):
    """Aggregate report from the resolver."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1.0.0"
    entities: list[ResolvedEntity] = Field(default_factory=list)
    has_ambiguities: bool = False
    has_failures: bool = False
    policy_used: str
    warnings: list[str] = Field(default_factory=list)


class ChemicalSynapseRecord(BaseModel):
    """Individual chemical synapse site (explicitly distinct from aggregated edge weight)."""

    model_config = ConfigDict(extra="forbid")

    synapse_id: str
    pre_root_id: LosslessSegmentId
    post_root_id: LosslessSegmentId
    x: float
    y: float
    z: float
    coordinate_metadata: CoordinateMetadata
    cleft_score: float | None = None
    neuropil: str | None = None
    predicted_nt: str | None = None
    nt_confidence: float | None = None


class EdgeRecord(BaseModel):
    """Aggregated directed neuron-to-neuron anatomical edge (NOT physiological weight)."""

    model_config = ConfigDict(extra="forbid")

    pre_root_id: LosslessSegmentId
    post_root_id: LosslessSegmentId
    hop: int = Field(ge=1)
    synapse_count: int = Field(ge=1)
    neuropil_breakdown: dict[str, int] = Field(default_factory=dict)
    pre_cell_type: str | None = None
    post_cell_type: str | None = None
    predicted_nt: str | None = None
    predicted_nt_conf: float | None = None
    mean_cleft_score: float | None = None
    weight_assumption_note: str = (
        "Anatomical chemical synapse count; does not represent measured physiological conductance."
    )


class CompletenessMetadata(BaseModel):
    """Explicit truncation, pagination, and completeness report for graph queries."""

    model_config = ConfigDict(extra="forbid")

    total_candidate_edges: int
    returned_edges: int
    truncated_by_top_k: bool = False
    truncated_by_max_edges: bool = False
    truncated_by_max_nodes: bool = False
    pagination_complete: bool = True
    empty_result_reason: str | None = None


class ConnectivityResult(BaseModel):
    """Deterministic output of the tracer."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1.0.0"
    seed_root_ids: list[LosslessSegmentId] = Field(default_factory=list)
    node_ids: list[LosslessSegmentId] = Field(default_factory=list)
    edges: list[EdgeRecord] = Field(default_factory=list)
    raw_synapses: list[ChemicalSynapseRecord] = Field(default_factory=list)
    shortest_paths: list[list[LosslessSegmentId]] = Field(default_factory=list)
    common_partners: list[LosslessSegmentId] = Field(default_factory=list)
    completeness: CompletenessMetadata
    warnings: list[str] = Field(default_factory=list)


class CellTypeEdgeRecord(BaseModel):
    """Cell-type-aggregated directed connectivity edge (NOT physiological weight).

    Aggregates every constituent ``root_id -> root_id`` chemical synapse count between all neurons
    of ``pre_cell_type`` and all neurons of ``post_cell_type``. Distinct from
    :class:`EdgeRecord`, which is a single neuron-to-neuron pair.
    """

    model_config = ConfigDict(extra="forbid")

    pre_cell_type: str
    post_cell_type: str
    total_synapses: int = Field(ge=1)
    connected_pair_count: int = Field(ge=1)
    distinct_pre_neurons: int = Field(ge=1)
    distinct_post_neurons: int = Field(ge=1)
    mean_synapses_per_connected_pair: float = Field(ge=0.0)
    max_single_pair_synapses: int = Field(ge=1)
    neuropil_breakdown: dict[str, int] = Field(default_factory=dict)
    dominant_nt: str | None = None
    dominant_nt_fraction: float | None = Field(default=None, ge=0.0, le=1.0)
    weight_assumption_note: str = (
        "Type-aggregated anatomical chemical synapse count across all constituent neuron pairs; "
        "not a physiological conductance, per-cell weight, or electrical gap junction."
    )


class CellTypeConnectivityResult(BaseModel):
    """Deterministic output of cell-type aggregation cell-type-aggregated connectivity analysis."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1.0.0"
    seed_cell_types: list[str] = Field(default_factory=list)
    direction: str = "downstream"
    resolved_seed_neurons: list[LosslessSegmentId] = Field(default_factory=list)
    unresolved_seed_cell_types: list[str] = Field(default_factory=list)
    edges: list[CellTypeEdgeRecord] = Field(default_factory=list)
    unannotated_partner_neurons: int = Field(default=0, ge=0)
    completeness: CompletenessMetadata
    warnings: list[str] = Field(default_factory=list)


class MorphologyMetrics(BaseModel):
    """Quantitative topological and geometric skeleton metrics."""

    model_config = ConfigDict(extra="forbid")

    root_id: LosslessSegmentId
    node_count: int = 0
    cable_length_um: float = 0.0
    branch_count: int = 0
    leaf_count: int = 0
    branch_to_leaf_ratio: float = 0.0
    max_strahler_order: int = 0
    connected_components: int = 0
    has_soma_annotation: bool = False
    suspicious_terminal_branches: int = 0
    suspicious_terminal_fraction: float = 0.0
    synapse_attachment_consistency: float | None = None
    proofreading_status: str | None = None
    reference_stratum: str = "unknown"
    reference_sample_size: int = 0
    cable_length_z_score: float | None = None


class NeuronQCResult(BaseModel):
    """Uncertainty-aware morphological QC verdict for a single neuron."""

    model_config = ConfigDict(extra="forbid")

    root_id: LosslessSegmentId
    cell_type: str | None = None
    super_class: str | None = None
    qc_status: QCStatus
    metrics: MorphologyMetrics
    anomalies: list[str] = Field(default_factory=list)
    uncertainty_note: str


class QCReport(BaseModel):
    """Aggregate morphological QC report."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1.0.0"
    results: list[NeuronQCResult] = Field(default_factory=list)
    summary_counts: dict[str, int] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class VerificationCheck(BaseModel):
    """Individual rule evaluated by the independent verification engine."""

    model_config = ConfigDict(extra="forbid")

    name: str
    passed: bool
    severity: str = "error"  # error | warning | info
    message: str
    evidence: dict[str, Any] = Field(default_factory=dict)


class VerificationReport(BaseModel):
    """Independent verification decision decoupled from execution."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1.0.0"
    overall_status: ExecutionStatus
    checks: list[VerificationCheck] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    negative_result_disambiguation: str | None = None


class ExecutionManifest(BaseModel):
    """Canonical provenance manifest enabling audit and replay/migration distinction."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1.0.0"
    run_id: str
    created_utc: datetime
    question: str
    plan_hash_sha256: str
    dataset: DatasetId
    datastack: str
    mode: DatasetMode
    materialization_version: int | None = None
    materialization_utc: datetime | None = None
    release_tag: str | None = None
    table_versions: dict[str, Any] = Field(default_factory=dict)
    original_root_ids: list[LosslessSegmentId] = Field(default_factory=list)
    reconciled_root_ids: list[LosslessSegmentId] = Field(default_factory=list)
    coordinate_metadata: CoordinateMetadata
    resolution_policy: str
    dependency_versions: dict[str, str] = Field(default_factory=dict)
    git_commit: str | None = None
    package_version: str
    random_seed: int
    api_request_metadata: list[dict[str, Any]] = Field(default_factory=list)
    completeness: CompletenessMetadata | None = None
    input_hashes: dict[str, str] = Field(default_factory=dict)
    output_hashes: dict[str, str] = Field(default_factory=dict)
    execution_duration_sec: float
    is_replay: bool = False
    is_migration: bool = False
    replay_requires_local_archive: bool = False
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    verification_status: ExecutionStatus
    artifact_paths: dict[str, str] = Field(default_factory=dict)


class PipelineRunBundle(BaseModel):
    """Complete in-memory bundle of a deterministic pipeline run."""

    model_config = ConfigDict(extra="forbid")

    plan: ExecutionPlan
    resolution: ResolutionReport
    graph: ConnectivityResult
    qc: QCReport
    verification: VerificationReport
    manifest: ExecutionManifest
    scene: dict[str, Any] = Field(default_factory=dict)
    report_markdown: str = ""
