"""Frozen 15-task the benchmark pilot specification (biological v783 + controlled drift/QC)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from flywire_agent.schemas.common import (
    DatasetId,
    DatasetMode,
    ExecutionStatus,
    QCStatus,
    ResolutionPolicyMode,
    SnapshotContext,
)
from flywire_agent.schemas.plan import (
    EntityQuerySpec,
    ExecutionPlan,
    QCConfig,
    ResolutionPolicy,
    TraversalSpec,
)


@dataclass(frozen=True)
class BenchmarkTask:
    task_id: str
    category: str
    data_origin: str  # "synthetic_controlled" | "biological_v783_excerpt"
    citation: str
    plan: ExecutionPlan
    expected_status: ExecutionStatus
    expected_resolved_ids: tuple[int, ...] = ()
    expected_top_k_partners: tuple[int, ...] = ()
    expected_edge_weights: dict[tuple[int, int], int] = field(default_factory=dict)
    expected_qc_flags: dict[int, QCStatus] = field(default_factory=dict)
    expects_ambiguity: bool = False
    expects_unavailable: bool = False
    expects_empty_graph: bool = False
    is_stale_drift_case: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


def _syn_ctx(version: int = 783) -> SnapshotContext:
    return SnapshotContext(
        dataset=DatasetId.FAFB_FLYWIRE,
        mode=DatasetMode.SYNTHETIC_FIXTURE,
        materialization_version=version,
    )


def get_pilot_15_tasks() -> list[BenchmarkTask]:
    """Return the frozen 15-task the benchmark pilot suite."""
    return [
        BenchmarkTask(
            task_id="CB01_clean_v783_visual_giant_fiber",
            category="clean_version_pinned",
            data_origin="synthetic_controlled",
            citation="Modeled on LC4/LPLC2->DNp01 pathway (Dorkenwald et al., Nature 2024; Schlegel et al., Nature 2024)",
            plan=ExecutionPlan(
                question="Trace downstream targets of LC4 and LPLC2 in v783",
                snapshot=_syn_ctx(783),
                entities=EntityQuerySpec(root_ids=[720575940990000001, 720575940990000002]),
                traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5),
            ),
            expected_status=ExecutionStatus.SUCCESS,
            expected_resolved_ids=(720575940990000001, 720575940990000002),
            expected_top_k_partners=(720575940990000003, 720575940990000004),
            expected_edge_weights={
                (720575940990000001, 720575940990000003): 48,
                (720575940990000002, 720575940990000003): 36,
                (720575940990000001, 720575940990000004): 14,
            },
        ),
        BenchmarkTask(
            task_id="CB02_historical_replay_v783",
            category="historical_replay",
            data_origin="synthetic_controlled",
            citation="Reproducibility replay check (Dorkenwald et al., Nature Methods 2025)",
            plan=ExecutionPlan(
                question="Replay Kenyon cell KCab-p downstream MBON connectivity at v783",
                snapshot=SnapshotContext(
                    dataset=DatasetId.FAFB_FLYWIRE,
                    mode=DatasetMode.SYNTHETIC_FIXTURE,
                    materialization_version=783,
                    is_replay=True,
                ),
                entities=EntityQuerySpec(root_ids=[720575940990000005]),
                traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5),
            ),
            expected_status=ExecutionStatus.SUCCESS,
            expected_resolved_ids=(720575940990000005,),
            expected_top_k_partners=(720575940990000006,),
            expected_edge_weights={(720575940990000005, 720575940990000006): 19},
        ),
        BenchmarkTask(
            task_id="CB03_stale_id_clean_merge_v630_to_v783",
            category="stale_id_merge",
            data_origin="synthetic_controlled",
            citation="CAVE ChunkedGraph many-to-one merge reconciliation (Dorkenwald et al., Nature Methods 2025)",
            plan=ExecutionPlan(
                question="Resolve stale v630 DNp01 fragment into v783 and trace downstream",
                snapshot=_syn_ctx(783),
                entities=EntityQuerySpec(
                    root_ids=[720575940990630003], source_materialization=630
                ),
                traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5),
            ),
            expected_status=ExecutionStatus.SUCCESS_WITH_WARNINGS,
            expected_resolved_ids=(720575940990000003,),
            expected_top_k_partners=(720575940990000009,),
            expected_edge_weights={(720575940990000003, 720575940990000009): 7},
            is_stale_drift_case=True,
        ),
        BenchmarkTask(
            task_id="CB04_ambiguous_split_55_45",
            category="ambiguous_split",
            data_origin="synthetic_controlled",
            citation="Fail-closed split ambiguity vs fafbseg largest-L2 heuristic (Schlegel / fafbseg-py)",
            plan=ExecutionPlan(
                question="Resolve ambiguous split v630 root ID 720575940990630010 into v783",
                snapshot=_syn_ctx(783),
                entities=EntityQuerySpec(
                    root_ids=[720575940990630010], source_materialization=630
                ),
                resolution_policy=ResolutionPolicy(mode=ResolutionPolicyMode.FAIL_CLOSED),
                traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5),
            ),
            expected_status=ExecutionStatus.AMBIGUOUS,
            expected_resolved_ids=(),
            expects_ambiguity=True,
            expects_empty_graph=True,
            is_stale_drift_case=True,
        ),
        BenchmarkTask(
            task_id="CB05_asymmetric_split_92_08",
            category="split_policy",
            data_origin="synthetic_controlled",
            citation="Asymmetric 92%/8% split quarantine under fail-closed default",
            plan=ExecutionPlan(
                question="Resolve asymmetric split v630 root ID 720575940990630020 into v783",
                snapshot=_syn_ctx(783),
                entities=EntityQuerySpec(
                    root_ids=[720575940990630020], source_materialization=630
                ),
                resolution_policy=ResolutionPolicy(mode=ResolutionPolicyMode.FAIL_CLOSED),
                traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5),
            ),
            expected_status=ExecutionStatus.AMBIGUOUS,
            expected_resolved_ids=(),
            expects_ambiguity=True,
            expects_empty_graph=True,
            is_stale_drift_case=True,
        ),
        BenchmarkTask(
            task_id="CB06_retired_snapshot_v500",
            category="snapshot_unavailable",
            data_origin="synthetic_controlled",
            citation="Historical materialization unavailability without silent fallback",
            plan=ExecutionPlan(
                question="Query retired historical snapshot v500",
                snapshot=_syn_ctx(500),
                entities=EntityQuerySpec(root_ids=[720575940990000001]),
                traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5),
            ),
            expected_status=ExecutionStatus.UNAVAILABLE,
            expects_unavailable=True,
            expects_empty_graph=True,
        ),
        BenchmarkTask(
            task_id="CB07_multihop_2hop_cycle_handling",
            category="multi_hop_cycle",
            data_origin="synthetic_controlled",
            citation="Central complex EPG<->PEN_a recurrent loop traversal",
            plan=ExecutionPlan(
                question="2-hop downstream traversal from EPG with cycle handling",
                snapshot=_syn_ctx(783),
                entities=EntityQuerySpec(root_ids=[720575940990000007]),
                traversal=TraversalSpec(mode="downstream", hops=2, min_synapses=5),
            ),
            expected_status=ExecutionStatus.SUCCESS_WITH_WARNINGS,
            expected_resolved_ids=(720575940990000007,),
            expected_top_k_partners=(720575940990000008,),
            expected_edge_weights={(720575940990000007, 720575940990000008): 31},
        ),
        BenchmarkTask(
            task_id="CB08_nt_and_neuropil_filtering",
            category="nt_neuropil_filter",
            data_origin="synthetic_controlled",
            citation="Eckstein et al., Cell 2024 neurotransmitter & neuropil filter semantics",
            plan=ExecutionPlan(
                question="Find GABAergic upstream inputs to DNp01 inside GNG",
                snapshot=_syn_ctx(783),
                entities=EntityQuerySpec(root_ids=[720575940990000003]),
                traversal=TraversalSpec(
                    mode="upstream",
                    hops=1,
                    min_synapses=5,
                    neuropils=["GNG"],
                    neurotransmitters=["gaba"],
                ),
            ),
            expected_status=ExecutionStatus.SUCCESS,
            expected_resolved_ids=(720575940990000003,),
            expected_top_k_partners=(720575940990000004,),
            expected_edge_weights={(720575940990000004, 720575940990000003): 22},
        ),
        BenchmarkTask(
            task_id="CB09_common_partners_lc4_lplc2",
            category="common_partners",
            data_origin="synthetic_controlled",
            citation="LC4 & LPLC2 convergence onto Giant Fiber DNp01",
            plan=ExecutionPlan(
                question="Find common downstream partners of LC4 and LPLC2",
                snapshot=_syn_ctx(783),
                entities=EntityQuerySpec(root_ids=[720575940990000001, 720575940990000002]),
                traversal=TraversalSpec(mode="common_partners", hops=1, min_synapses=10),
            ),
            expected_status=ExecutionStatus.SUCCESS,
            expected_resolved_ids=(720575940990000001, 720575940990000002),
            expected_top_k_partners=(720575940990000003,),
            expected_edge_weights={
                (720575940990000001, 720575940990000003): 48,
                (720575940990000002, 720575940990000003): 36,
            },
        ),
        BenchmarkTask(
            task_id="CB10_negative_result_disambiguation",
            category="negative_result",
            data_origin="synthetic_controlled",
            citation="Negative-result disambiguation: genuine absence vs broken ID",
            plan=ExecutionPlan(
                question="Check downstream partners of isolated valid neuron",
                snapshot=_syn_ctx(783),
                entities=EntityQuerySpec(root_ids=[720575940990000011]),
                traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5),
            ),
            expected_status=ExecutionStatus.SUCCESS,
            expected_resolved_ids=(720575940990000011,),
            expects_empty_graph=True,
        ),
        BenchmarkTask(
            task_id="CB11_qc_compact_valid_kenyon_cell",
            category="morphological_qc_negative_control",
            data_origin="synthetic_controlled",
            citation="Stratified QC avoids penalizing compact Kenyon cells (Schlegel et al., Nature 2024)",
            plan=ExecutionPlan(
                question="Assess morphology QC of compact KCab-p Kenyon cell",
                snapshot=_syn_ctx(783),
                entities=EntityQuerySpec(root_ids=[720575940990000005]),
                qc=QCConfig(enabled=True, stratify_by="super_class"),
                traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5),
            ),
            expected_status=ExecutionStatus.SUCCESS,
            expected_resolved_ids=(720575940990000005,),
            expected_qc_flags={720575940990000005: QCStatus.PASSED},
        ),
        BenchmarkTask(
            task_id="CB12_qc_orphan_and_false_merge_detection",
            category="morphological_qc_anomalies",
            data_origin="synthetic_controlled",
            citation="Automated detection of orphan split fragments and outlier_seg merges",
            plan=ExecutionPlan(
                question="Assess morphological QC on orphan fragment and outlier_seg merge",
                snapshot=_syn_ctx(783),
                entities=EntityQuerySpec(
                    root_ids=[720575940990000009, 720575940990000010]
                ),
                qc=QCConfig(enabled=True, stratify_by="super_class"),
                traversal=TraversalSpec(mode="upstream", hops=1, min_synapses=1),
            ),
            expected_status=ExecutionStatus.SUCCESS_WITH_WARNINGS,
            expected_resolved_ids=(720575940990000009, 720575940990000010),
            expected_qc_flags={
                720575940990000009: QCStatus.SUSPECTED_MORPHOLOGICAL_ANOMALY,
                720575940990000010: QCStatus.VERIFIED_SEGMENTATION_ISSUE,
            },
        ),
        BenchmarkTask(
            task_id="CB13_coordinate_and_scene_validity",
            category="visualization_validity",
            data_origin="synthetic_controlled",
            citation="Lossless 64-bit Neuroglancer state JSON & 4x4x40nm coordinate metadata",
            plan=ExecutionPlan(
                question="Render coordinate-validated scene with raw chemical synapses",
                snapshot=_syn_ctx(783),
                entities=EntityQuerySpec(root_ids=[720575940990000001]),
                traversal=TraversalSpec(
                    mode="downstream", hops=1, min_synapses=5, include_raw_synapses=True
                ),
                render_scene=True,
            ),
            expected_status=ExecutionStatus.SUCCESS,
            expected_resolved_ids=(720575940990000001,),
            expected_top_k_partners=(720575940990000003, 720575940990000004),
        ),
        BenchmarkTask(
            task_id="CB14_provenance_manifest_integrity",
            category="provenance_completeness",
            data_origin="synthetic_controlled",
            citation="Canonical provenance manifest & lossless Parquet serialization",
            plan=ExecutionPlan(
                question="Verify provenance completeness for EPG circuit",
                snapshot=_syn_ctx(783),
                entities=EntityQuerySpec(cell_types=["EPG"]),
                traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5),
            ),
            expected_status=ExecutionStatus.SUCCESS_WITH_WARNINGS,
            expected_resolved_ids=(720575940990000007,),
            expected_top_k_partners=(720575940990000008,),
        ),
        BenchmarkTask(
            task_id="CB15_biological_v783_real_annotations_check",
            category="biological_v783_metadata",
            data_origin="biological_v783_excerpt",
            citation="Verified v783 neurons from flyconnectome/flywire_annotations (Schlegel et al., Nature 2024)",
            plan=ExecutionPlan(
                question="Resolve verified biological v783 LC4, LPLC2, KCab-p, and EPG root IDs",
                snapshot=SnapshotContext(
                    dataset=DatasetId.FAFB_FLYWIRE,
                    mode=DatasetMode.STATIC_RELEASE,
                    materialization_version=783,
                    release_tag="v783-biological-excerpt",
                    archive_path="tests/fixtures/v783_biological_excerpt",
                ),
                entities=EntityQuerySpec(
                    root_ids=[
                        720575940618002644,  # LC4 left
                        720575940626745392,  # LPLC2 right
                        720575940627048522,  # KCab-p left
                        720575940614297640,  # EPG right
                    ]
                ),
                traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5),
                qc=QCConfig(enabled=True, stratify_by="super_class"),
            ),
            expected_status=ExecutionStatus.SUCCESS,
            expected_resolved_ids=(
                720575940614297640,
                720575940618002644,
                720575940626745392,
                720575940627048522,
            ),
            expects_empty_graph=True,
            metadata={"excerpt_annotations_only": True},
        ),
    ]
