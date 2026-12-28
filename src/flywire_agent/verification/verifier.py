"""Independent verifier decoupled from query planning and execution."""

from __future__ import annotations

from typing import Any

from flywire_agent.datasets.registry import get_dataset_capability
from flywire_agent.schemas.common import (
    ExecutionStatus,
    QCStatus,
    ResolutionStatus,
    parse_segment_id,
)
from flywire_agent.schemas.plan import ExecutionPlan
from flywire_agent.schemas.results import (
    ConnectivityResult,
    ExecutionManifest,
    QCReport,
    ResolutionReport,
    VerificationCheck,
    VerificationReport,
)
from flywire_agent.storage.cache import sha256_json


class IndependentVerifier:
    """Independently audits dataset, snapshot, resolution, graph, QC, scene, and manifest."""

    def verify(
        self,
        *,
        plan: ExecutionPlan,
        resolution: ResolutionReport,
        graph: ConnectivityResult,
        qc: QCReport,
        manifest: ExecutionManifest,
        scene: dict[str, Any] | None = None,
    ) -> VerificationReport:
        checks: list[VerificationCheck] = []
        active_snap = plan.target_snapshot or plan.snapshot

        # 1. Dataset and capability check
        cap = get_dataset_capability(active_snap.dataset)
        ds_ok = cap.supported and active_snap.mode in cap.supported_modes
        checks.append(
            VerificationCheck(
                name="dataset_selection_and_capability",
                passed=ds_ok,
                severity="error",
                message=(
                    f"Dataset {active_snap.dataset.value} ({active_snap.mode.value}) supported."
                    if ds_ok
                    else f"Unsupported dataset/mode: {active_snap.dataset.value}/{active_snap.mode.value}"
                ),
            )
        )

        # 2. Snapshot consistency and anti-fallback check
        entity_snap_ok = all(
            ent.dataset == active_snap.dataset
            and (
                ent.target_materialization == active_snap.materialization_version
                or active_snap.materialization_version is None
            )
            for ent in resolution.entities
        )
        snap_ok = (
            manifest.dataset == active_snap.dataset
            and manifest.materialization_version == active_snap.materialization_version
            and not active_snap.allow_fallback_to_latest
            and entity_snap_ok
        )
        checks.append(
            VerificationCheck(
                name="snapshot_context_consistency",
                passed=snap_ok,
                severity="error",
                message=(
                    f"Snapshot context consistently bound to v{active_snap.materialization_version}."
                    if snap_ok
                    else "Snapshot context mismatch or silent fallback detected."
                ),
            )
        )

        # 3. Input and resolved ID validity (64-bit positive uint64)
        invalid_ids: list[str] = []
        for ent in resolution.entities:
            for candidate_val in (ent.original_root_id, ent.resolved_root_id):
                if candidate_val is not None:
                    try:
                        parse_segment_id(candidate_val)
                    except ValueError:
                        invalid_ids.append(str(candidate_val))
        ids_ok = len(invalid_ids) == 0
        checks.append(
            VerificationCheck(
                name="segment_id_validity",
                passed=ids_ok,
                severity="error",
                message=(
                    "All segment IDs are valid positive 64-bit integers."
                    if ids_ok
                    else f"Invalid segment IDs detected: {invalid_ids}"
                ),
            )
        )

        # 4. Snapshot availability and ambiguity / split-merge check
        unavailable = [
            e for e in resolution.entities if e.status == ResolutionStatus.SNAPSHOT_UNAVAILABLE
        ]
        ambiguous = [
            e
            for e in resolution.entities
            if e.status in (ResolutionStatus.AMBIGUOUS, ResolutionStatus.ONE_TO_MANY_SPLIT)
            and e.resolved_root_id is None
        ]
        unresolved = [e for e in resolution.entities if e.status == ResolutionStatus.UNRESOLVED]
        diag_overrides = [
            e
            for e in resolution.entities
            if e.mapping_method == "largest_l2_diagnostic_override"
        ]
        checks.append(
            VerificationCheck(
                name="resolution_provenance_and_ambiguity",
                passed=len(unavailable) == 0 and len(ambiguous) == 0 and len(unresolved) == 0,
                severity="error" if (unavailable or ambiguous) else "warning",
                message=(
                    f"Resolved {len(resolution.entities)} entities cleanly."
                    if not (unavailable or ambiguous or unresolved)
                    else (
                        f"unavailable={len(unavailable)}, ambiguous_quarantined={len(ambiguous)}, "
                        f"unresolved={len(unresolved)}, diagnostic_overrides={len(diag_overrides)}"
                    )
                ),
            )
        )

        # 5. Traversal filter and aggregation correctness
        node_set = set(graph.node_ids)
        seen_edges: set[tuple[int, int, int]] = set()
        filter_violations: list[str] = []
        agg_violations: list[str] = []
        spec = plan.traversal
        for edge in graph.edges:
            if edge.pre_root_id not in node_set or edge.post_root_id not in node_set:
                filter_violations.append(f"dangling_edge:{edge.pre_root_id}->{edge.post_root_id}")
            key = (edge.pre_root_id, edge.post_root_id, edge.hop)
            if key in seen_edges:
                filter_violations.append(f"duplicate_edge:{key}")
            seen_edges.add(key)
            if edge.synapse_count < spec.min_synapses:
                filter_violations.append(f"below_min_synapses:{key}")
            if spec.min_cleft_score is not None and (
                edge.mean_cleft_score is None or edge.mean_cleft_score < spec.min_cleft_score
            ):
                filter_violations.append(f"cleft_score_violation:{key}")
            if spec.min_nt_confidence is not None and (
                edge.predicted_nt_conf is None or edge.predicted_nt_conf < spec.min_nt_confidence
            ):
                filter_violations.append(f"nt_confidence_violation:{key}")
            if spec.neuropils and edge.neuropil_breakdown:
                allowed_np = set(spec.neuropils)
                if not (set(edge.neuropil_breakdown) & allowed_np):
                    filter_violations.append(f"neuropil_filter_mismatch:{key}")
            if edge.hop > spec.hops:
                filter_violations.append(f"exceeds_hops:{key}")
            if spec.neurotransmitters and edge.predicted_nt:
                allowed_nt = {n.lower() for n in spec.neurotransmitters}
                if edge.predicted_nt.lower() not in allowed_nt:
                    filter_violations.append(f"nt_filter_mismatch:{key}")
            if edge.neuropil_breakdown and sum(edge.neuropil_breakdown.values()) != edge.synapse_count:
                agg_violations.append(f"neuropil_sum_mismatch:{key}")
        for syn in graph.raw_synapses:
            if syn.coordinate_metadata.space != manifest.coordinate_metadata.space:
                filter_violations.append(f"raw_synapse_coordinate_mismatch:{syn.synapse_id}")
        if len(graph.edges) > spec.max_edges:
            filter_violations.append("exceeds_max_edges")
        if len(graph.node_ids) > spec.max_nodes:
            filter_violations.append("exceeds_max_nodes")

        checks.append(
            VerificationCheck(
                name="graph_filter_and_aggregation_integrity",
                passed=not filter_violations and not agg_violations,
                severity="error",
                message=(
                    "Graph topology, filters, and synapse aggregation sums verified."
                    if not (filter_violations or agg_violations)
                    else f"Violations: {filter_violations + agg_violations}"
                ),
            )
        )

        # 6. Completeness and negative-result disambiguation
        disambiguation: str | None = None
        if len(graph.edges) == 0:
            if unavailable:
                disambiguation = "empty_due_to_unavailable_snapshot"
            elif ambiguous:
                disambiguation = "empty_due_to_quarantined_ambiguous_entities"
            elif unresolved or not graph.seed_root_ids:
                disambiguation = "empty_due_to_unresolved_or_invalid_seed_identifiers"
            elif not graph.completeness.pagination_complete:
                disambiguation = "empty_due_to_incomplete_pagination"
            else:
                disambiguation = "genuine_zero_connectivity_under_active_filters"

        completeness_ok = (
            graph.completeness.pagination_complete
            and not graph.completeness.truncated_by_max_edges
            and not graph.completeness.truncated_by_max_nodes
        )
        checks.append(
            VerificationCheck(
                name="query_completeness_and_pagination",
                passed=completeness_ok,
                severity="warning",
                message=(
                    "Query pagination complete."
                    if completeness_ok
                    else "Query results truncated by pagination/edge/node limit (PARTIAL)."
                ),
                evidence={"disambiguation": disambiguation} if disambiguation else {},
            )
        )

        # 7. Morphological QC consistency
        qc_issues = [
            q
            for q in qc.results
            if q.qc_status
            in (
                QCStatus.VERIFIED_SEGMENTATION_ISSUE,
                QCStatus.SUSPECTED_MORPHOLOGICAL_ANOMALY,
                QCStatus.HUMAN_REVIEW_REQUIRED,
            )
        ]
        qc_coverage_ok = (not plan.qc.enabled) or (len(qc.results) >= len(graph.node_ids))
        checks.append(
            VerificationCheck(
                name="morphological_qc_consistency",
                passed=qc_coverage_ok and len(qc_issues) == 0,
                severity="warning" if qc_coverage_ok else "error",
                message=(
                    f"QC assessed {len(qc.results)} neurons with 0 structural issues."
                    if qc_coverage_ok and not qc_issues
                    else f"QC flagged {len(qc_issues)} neurons; coverage_ok={qc_coverage_ok}."
                ),
            )
        )

        # 8. Visualization coordinate space and lossless ID check
        if plan.render_scene and scene is not None:
            scene_warnings = self._verify_scene(scene, manifest)
            checks.append(
                VerificationCheck(
                    name="visualization_coordinate_consistency",
                    passed=len(scene_warnings) == 0,
                    severity="warning" if scene_warnings else "info",
                    message=(
                        "Neuroglancer scene coordinates and lossless segment IDs verified."
                        if not scene_warnings
                        else "; ".join(scene_warnings)
                    ),
                )
            )

        # 9. Manifest consistency
        expected_plan_hash = sha256_json(plan.model_dump(mode="json"))
        manifest_ok = manifest.plan_hash_sha256 == expected_plan_hash
        checks.append(
            VerificationCheck(
                name="manifest_plan_hash_consistency",
                passed=manifest_ok,
                severity="error",
                message=(
                    "Manifest plan SHA-256 matches canonical execution plan."
                    if manifest_ok
                    else "Manifest plan SHA-256 mismatch."
                ),
            )
        )

        # Aggregate final ExecutionStatus strictly
        errors = [c.message for c in checks if not c.passed and c.severity == "error"]
        warnings = [c.message for c in checks if not c.passed and c.severity == "warning"]
        if diag_overrides:
            warnings.append(
                f"{len(diag_overrides)} entity/entities resolved via diagnostic L2 override."
            )

        if not ds_ok or not snap_ok or not ids_ok or not manifest_ok or filter_violations or agg_violations:
            overall = ExecutionStatus.FAILED_VERIFICATION
        elif unavailable:
            overall = ExecutionStatus.UNAVAILABLE
        elif ambiguous:
            overall = ExecutionStatus.AMBIGUOUS
        elif unresolved and not graph.seed_root_ids:
            overall = ExecutionStatus.FAILED
        elif not completeness_ok or (unresolved and graph.seed_root_ids):
            overall = ExecutionStatus.PARTIAL
        elif warnings:
            overall = ExecutionStatus.SUCCESS_WITH_WARNINGS
        else:
            overall = ExecutionStatus.SUCCESS

        return VerificationReport(
            overall_status=overall,
            checks=checks,
            warnings=warnings,
            errors=errors,
            negative_result_disambiguation=disambiguation,
        )

    @staticmethod
    def _verify_scene(scene: dict[str, Any], manifest: ExecutionManifest) -> list[str]:
        issues: list[str] = []
        meta = scene.get("flywire_agent_metadata", {})
        if meta.get("coordinate_space") != manifest.coordinate_metadata.space.value:
            issues.append(
                f"Scene coordinate space '{meta.get('coordinate_space')}' differs from "
                f"manifest '{manifest.coordinate_metadata.space.value}'."
            )
        if not meta.get("historical_reconstruction_faithful", True):
            issues.append(
                "Scene cannot faithfully reconstruct historical segmentation on live viewer layers."
            )
        for layer in scene.get("layers", []):
            if layer.get("type") == "segmentation":
                for seg in layer.get("segments", []):
                    if not isinstance(seg, str):
                        issues.append(f"Non-string segment ID in Neuroglancer layer: {seg!r}")
        return issues
