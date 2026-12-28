"""Version-aware, fail-closed identifier reconciliation engine (the resolver)."""

from __future__ import annotations

from typing import Any

from flywire_agent.datasets.base import ConnectomeAdapter
from flywire_agent.datasets.errors import SnapshotUnavailableError
from flywire_agent.schemas.common import (
    ResolutionPolicyMode,
    ResolutionStatus,
    SnapshotContext,
)
from flywire_agent.schemas.plan import EntityQuerySpec, ResolutionPolicy
from flywire_agent.schemas.results import CandidateMapping, ResolutionReport, ResolvedEntity


class Resolver:
    """Resolve biological and segmentation identifiers with explicit split/merge provenance."""

    def __init__(self, adapter: ConnectomeAdapter) -> None:
        self.adapter = adapter

    def resolve(
        self,
        entity_spec: EntityQuerySpec,
        context: SnapshotContext,
        policy: ResolutionPolicy,
    ) -> ResolutionReport:
        entities: list[ResolvedEntity] = []
        warnings: list[str] = []
        target_mat = context.materialization_version
        source_mat = entity_spec.source_materialization or target_mat

        try:
            self.adapter.validate_snapshot(context)
        except SnapshotUnavailableError as exc:
            for rid in entity_spec.root_ids:
                entities.append(
                    ResolvedEntity(
                        dataset=context.dataset,
                        source_materialization=source_mat,
                        target_materialization=target_mat,
                        original_input=str(rid),
                        input_kind="root_id",
                        original_root_id=rid,
                        resolved_root_id=None,
                        mapping_method="snapshot_validation",
                        mapping_confidence=0.0,
                        status=ResolutionStatus.SNAPSHOT_UNAVAILABLE,
                        ambiguity_reason=str(exc),
                    )
                )
            if not entities:
                entities.append(
                    ResolvedEntity(
                        dataset=context.dataset,
                        source_materialization=source_mat,
                        target_materialization=target_mat,
                        original_input="selector_query",
                        input_kind="annotation_selector",
                        mapping_method="snapshot_validation",
                        mapping_confidence=0.0,
                        status=ResolutionStatus.SNAPSHOT_UNAVAILABLE,
                        ambiguity_reason=str(exc),
                    )
                )
            return ResolutionReport(
                entities=entities,
                has_ambiguities=False,
                has_failures=True,
                policy_used=policy.mode.value,
                warnings=[str(exc)],
            )

        # 1. Deduplicate and resolve root_ids via lineage inspection
        seen_roots: set[int] = set()
        for rid in entity_spec.root_ids:
            if rid in seen_roots:
                warnings.append(f"Duplicate input root_id skipped: {rid}")
                continue
            seen_roots.add(rid)
            entities.append(
                self._resolve_single_root(rid, source_mat, target_mat, context, policy, warnings)
            )

        # 2. Resolve supervoxel_ids atomically at target snapshot
        seen_sv: set[int] = set()
        for sv in entity_spec.supervoxel_ids:
            if sv in seen_sv:
                warnings.append(f"Duplicate input supervoxel_id skipped: {sv}")
                continue
            seen_sv.add(sv)
            mapped = self.adapter.lookup_supervoxel(sv, context)
            if mapped is None:
                entities.append(
                    ResolvedEntity(
                        dataset=context.dataset,
                        source_materialization=source_mat,
                        target_materialization=target_mat,
                        original_input=str(sv),
                        input_kind="supervoxel_id",
                        resolved_root_id=None,
                        mapping_method="supervoxel_to_root",
                        mapping_confidence=0.0,
                        status=ResolutionStatus.UNRESOLVED,
                        ambiguity_reason="Supervoxel ID not found in target snapshot.",
                    )
                )
            else:
                meta = self._fetch_single_annotation(mapped, context, warnings)
                entities.append(
                    ResolvedEntity(
                        dataset=context.dataset,
                        source_materialization=source_mat,
                        target_materialization=target_mat,
                        original_input=str(sv),
                        input_kind="supervoxel_id",
                        resolved_root_id=mapped,
                        candidate_targets=[
                            CandidateMapping(
                                candidate_root_id=mapped,
                                overlap_score=1.0,
                                lineage_relation="supervoxel_lookup",
                            )
                        ],
                        lineage_evidence=[f"supervoxel:{sv}->root:{mapped}"],
                        mapping_method="supervoxel_to_root",
                        mapping_confidence=1.0,
                        status=ResolutionStatus.UNIQUELY_RESOLVED,
                        cell_type=meta.get("cell_type"),
                        super_class=meta.get("super_class"),
                        top_nt=meta.get("top_nt"),
                        top_nt_conf=meta.get("top_nt_conf"),
                        annotation_status=meta.get("status"),
                    )
                )

        # 3. Resolve cell_type / hemibrain_type / annotation_filters / coordinates
        if (
            entity_spec.cell_types
            or entity_spec.hemibrain_types
            or entity_spec.annotation_filters
            or entity_spec.coordinates
        ):
            selector_only = EntityQuerySpec(
                cell_types=entity_spec.cell_types,
                hemibrain_types=entity_spec.hemibrain_types,
                annotation_filters=entity_spec.annotation_filters,
                coordinates=entity_spec.coordinates,
            )
            ann_rows = self.adapter.query_annotations(selector_only, context)
            if not ann_rows:
                entities.append(
                    ResolvedEntity(
                        dataset=context.dataset,
                        source_materialization=source_mat,
                        target_materialization=target_mat,
                        original_input=str(
                            entity_spec.cell_types
                            or entity_spec.hemibrain_types
                            or entity_spec.annotation_filters
                            or "spatial_query"
                        ),
                        input_kind="annotation_query",
                        resolved_root_id=None,
                        mapping_method="annotation_lookup",
                        mapping_confidence=0.0,
                        status=ResolutionStatus.UNRESOLVED,
                        ambiguity_reason="No neurons matched the requested annotation/spatial filter.",
                    )
                )
            else:
                for row in sorted(ann_rows, key=lambda r: int(r["root_id"])):
                    rid = int(row["root_id"])
                    if rid in seen_roots:
                        continue
                    seen_roots.add(rid)
                    entities.append(
                        ResolvedEntity(
                            dataset=context.dataset,
                            source_materialization=source_mat,
                            target_materialization=target_mat,
                            original_input=str(row.get("cell_type") or rid),
                            input_kind="annotation_query",
                            original_root_id=rid,
                            resolved_root_id=rid,
                            candidate_targets=[
                                CandidateMapping(
                                    candidate_root_id=rid,
                                    overlap_score=1.0,
                                    lineage_relation="annotation_match",
                                )
                            ],
                            lineage_evidence=[f"annotation_match:{row.get('cell_type', '')}"],
                            mapping_method="annotation_lookup",
                            mapping_confidence=1.0,
                            status=ResolutionStatus.UNIQUELY_RESOLVED,
                            cell_type=row.get("cell_type"),
                            super_class=row.get("super_class"),
                            top_nt=row.get("top_nt"),
                            top_nt_conf=row.get("top_nt_conf"),
                            annotation_status=row.get("status"),
                        )
                    )

        # 4. Dataset-specific identifiers (e.g., vfb_id, fbbt_id)
        for ident in entity_spec.dataset_identifiers:
            ann_rows = self.adapter.query_annotations(
                EntityQuerySpec(annotation_filters={"vfb_id": ident}), context
            )
            if not ann_rows:
                ann_rows = self.adapter.query_annotations(
                    EntityQuerySpec(annotation_filters={"fbbt_id": ident}), context
                )
            if not ann_rows:
                entities.append(
                    ResolvedEntity(
                        dataset=context.dataset,
                        source_materialization=source_mat,
                        target_materialization=target_mat,
                        original_input=ident,
                        input_kind="dataset_identifier",
                        mapping_method="dataset_identifier_lookup",
                        mapping_confidence=0.0,
                        status=ResolutionStatus.UNRESOLVED,
                        ambiguity_reason=f"Dataset identifier '{ident}' matched no neuron in snapshot.",
                    )
                )
            else:
                for row in sorted(ann_rows, key=lambda r: int(r["root_id"])):
                    rid = int(row["root_id"])
                    if rid in seen_roots:
                        continue
                    seen_roots.add(rid)
                    entities.append(
                        ResolvedEntity(
                            dataset=context.dataset,
                            source_materialization=source_mat,
                            target_materialization=target_mat,
                            original_input=ident,
                            input_kind="dataset_identifier",
                            original_root_id=rid,
                            resolved_root_id=rid,
                            candidate_targets=[
                                CandidateMapping(
                                    candidate_root_id=rid,
                                    overlap_score=1.0,
                                    lineage_relation="dataset_identifier_match",
                                )
                            ],
                            mapping_method="dataset_identifier_lookup",
                            mapping_confidence=1.0,
                            status=ResolutionStatus.UNIQUELY_RESOLVED,
                            cell_type=row.get("cell_type"),
                            super_class=row.get("super_class"),
                            top_nt=row.get("top_nt"),
                            top_nt_conf=row.get("top_nt_conf"),
                            annotation_status=row.get("status"),
                        )
                    )

        has_ambiguities = any(
            e.status in (ResolutionStatus.AMBIGUOUS, ResolutionStatus.ONE_TO_MANY_SPLIT)
            and e.resolved_root_id is None
            for e in entities
        )
        has_failures = any(
            e.status
            in (
                ResolutionStatus.UNRESOLVED,
                ResolutionStatus.INVALID,
                ResolutionStatus.UNSUPPORTED,
                ResolutionStatus.SNAPSHOT_UNAVAILABLE,
            )
            for e in entities
        )
        return ResolutionReport(
            entities=entities,
            has_ambiguities=has_ambiguities,
            has_failures=has_failures,
            policy_used=policy.mode.value,
            warnings=warnings,
        )

    def _fetch_single_annotation(
        self, root_id: int, context: SnapshotContext, warnings: list[str] | None = None
    ) -> dict[str, Any]:
        rows = self.adapter.query_annotations(EntityQuerySpec(root_ids=[root_id]), context)
        if len(rows) > 1 and warnings is not None:
            cell_types = {str(r.get("cell_type")) for r in rows if r.get("cell_type")}
            nts = {str(r.get("top_nt")) for r in rows if r.get("top_nt")}
            if len(cell_types) > 1 or len(nts) > 1:
                warnings.append(
                    f"Conflicting duplicate annotation rows for root_id {root_id}: "
                    f"cell_types={sorted(cell_types)}, nts={sorted(nts)}"
                )
        return rows[0] if rows else {}

    def _resolve_single_root(
        self,
        root_id: int,
        source_mat: int | None,
        target_mat: int | None,
        context: SnapshotContext,
        policy: ResolutionPolicy,
        warnings: list[str] | None = None,
    ) -> ResolvedEntity:
        lineage = self.adapter.resolve_root_lineage(root_id, source_mat, target_mat)
        if lineage.snapshot_unavailable:
            return ResolvedEntity(
                dataset=context.dataset,
                source_materialization=source_mat,
                target_materialization=target_mat,
                original_input=str(root_id),
                input_kind="root_id",
                original_root_id=root_id,
                resolved_root_id=None,
                lineage_evidence=lineage.lineage_events,
                mapping_method="chunkedgraph_lineage",
                mapping_confidence=0.0,
                status=ResolutionStatus.SNAPSHOT_UNAVAILABLE,
                ambiguity_reason="Requested source or target materialization snapshot is unavailable.",
            )

        candidates = [
            CandidateMapping(
                candidate_root_id=cid,
                overlap_score=float(lineage.overlap_scores.get(cid, 0.0)),
                shared_l2_count=lineage.shared_l2_counts.get(cid),
                total_source_l2_count=lineage.total_source_l2_count,
                lineage_relation=lineage.relation_hint,
            )
            for cid in lineage.candidate_root_ids
        ]
        candidates.sort(key=lambda c: (-c.overlap_score, c.candidate_root_id))

        if (lineage.is_valid_at_target and candidates == []) or (
            lineage.is_valid_at_target and len(candidates) == 1 and candidates[0].candidate_root_id == root_id
        ):
            meta = self._fetch_single_annotation(root_id, context, warnings)
            return ResolvedEntity(
                dataset=context.dataset,
                source_materialization=source_mat,
                target_materialization=target_mat,
                original_input=str(root_id),
                input_kind="root_id",
                original_root_id=root_id,
                resolved_root_id=root_id,
                candidate_targets=candidates,
                lineage_evidence=lineage.lineage_events,
                mapping_method="exact_snapshot_match",
                mapping_confidence=1.0,
                status=ResolutionStatus.UNCHANGED,
                cell_type=meta.get("cell_type"),
                super_class=meta.get("super_class"),
                top_nt=meta.get("top_nt"),
                top_nt_conf=meta.get("top_nt_conf"),
                annotation_status=meta.get("status"),
            )

        if len(candidates) == 0:
            return ResolvedEntity(
                dataset=context.dataset,
                source_materialization=source_mat,
                target_materialization=target_mat,
                original_input=str(root_id),
                input_kind="root_id",
                original_root_id=root_id,
                resolved_root_id=None,
                lineage_evidence=lineage.lineage_events,
                mapping_method="chunkedgraph_lineage",
                mapping_confidence=0.0,
                status=ResolutionStatus.UNRESOLVED,
                ambiguity_reason="Root ID not found and has no resolvable successor in target snapshot.",
            )

        if len(candidates) == 1:
            target_id = candidates[0].candidate_root_id
            if not policy.allow_many_to_one_merge and lineage.relation_hint == "merge":
                return ResolvedEntity(
                    dataset=context.dataset,
                    source_materialization=source_mat,
                    target_materialization=target_mat,
                    original_input=str(root_id),
                    input_kind="root_id",
                    original_root_id=root_id,
                    resolved_root_id=None,
                    candidate_targets=candidates,
                    lineage_evidence=lineage.lineage_events,
                    mapping_method="chunkedgraph_lineage",
                    mapping_confidence=candidates[0].overlap_score,
                    status=ResolutionStatus.AMBIGUOUS,
                    ambiguity_reason="Many-to-one merge disallowed by active resolution policy.",
                )
            meta = self._fetch_single_annotation(target_id, context, warnings)
            status = (
                ResolutionStatus.MANY_TO_ONE_MERGE
                if lineage.relation_hint == "merge"
                else ResolutionStatus.UNIQUELY_RESOLVED
            )
            return ResolvedEntity(
                dataset=context.dataset,
                source_materialization=source_mat,
                target_materialization=target_mat,
                original_input=str(root_id),
                input_kind="root_id",
                original_root_id=root_id,
                resolved_root_id=target_id,
                candidate_targets=candidates,
                lineage_evidence=lineage.lineage_events,
                mapping_method="chunkedgraph_lineage_single_successor",
                mapping_confidence=candidates[0].overlap_score or 1.0,
                status=status,
                cell_type=meta.get("cell_type"),
                super_class=meta.get("super_class"),
                top_nt=meta.get("top_nt"),
                top_nt_conf=meta.get("top_nt_conf"),
                annotation_status=meta.get("status"),
            )

        # One-to-many split (>= 2 candidates): apply policy strictly!
        top = candidates[0]
        if (
            policy.mode == ResolutionPolicyMode.LARGEST_L2_DIAGNOSTIC
            and policy.allow_one_to_many_auto_select
            and top.overlap_score >= policy.min_l2_overlap
        ):
            meta = self._fetch_single_annotation(top.candidate_root_id, context)
            return ResolvedEntity(
                dataset=context.dataset,
                source_materialization=source_mat,
                target_materialization=target_mat,
                original_input=str(root_id),
                input_kind="root_id",
                original_root_id=root_id,
                resolved_root_id=top.candidate_root_id,
                candidate_targets=candidates,
                lineage_evidence=lineage.lineage_events,
                mapping_method="largest_l2_diagnostic_override",
                mapping_confidence=top.overlap_score,
                status=ResolutionStatus.ONE_TO_MANY_SPLIT,
                ambiguity_reason=(
                    f"Diagnostic override selected largest L2 candidate ({top.overlap_score:.2%}); "
                    "biological identity across split remains uncertain."
                ),
                cell_type=meta.get("cell_type"),
                super_class=meta.get("super_class"),
                top_nt=meta.get("top_nt"),
                top_nt_conf=meta.get("top_nt_conf"),
                annotation_status=meta.get("status"),
            )

        # Default fail-closed / quarantine: DO NOT guess biological identity from largest overlap
        return ResolvedEntity(
            dataset=context.dataset,
            source_materialization=source_mat,
            target_materialization=target_mat,
            original_input=str(root_id),
            input_kind="root_id",
            original_root_id=root_id,
            resolved_root_id=None,
            candidate_targets=candidates,
            lineage_evidence=lineage.lineage_events,
            mapping_method="fail_closed_split_quarantine",
            mapping_confidence=top.overlap_score,
            status=ResolutionStatus.ONE_TO_MANY_SPLIT,
            ambiguity_reason=(
                f"Root ID {root_id} split into {len(candidates)} candidate fragments "
                f"(top overlap {top.overlap_score:.2%}); quarantined fail-closed by policy '{policy.mode.value}'."
            ),
        )
