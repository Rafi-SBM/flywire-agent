"""Connectivity summed by cell type.

:class:`~flywire_agent.connectivity.tracer.Tracer` ranks neuron-to-neuron pairs and keeps
``top_k`` of them *in total*, not per neuron. With many seed neurons, a pathway made of many
small connections falls out of that list. This module keeps every pair and only ranks after
summing by type, so such pathways stay visible.

Labels come from the annotation table. FlyWire v783 (annotations v2.1.0) names some types only
in ``hemibrain_type`` (LPLC2) and others in ``cell_type`` (DNp01). The default ``auto`` uses
``cell_type`` and falls back to ``hemibrain_type``.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from flywire_agent.datasets.base import ConnectomeAdapter
from flywire_agent.schemas.common import ExecutionStatus, SnapshotContext
from flywire_agent.schemas.plan import EntityQuerySpec, TypeAggregationSpec
from flywire_agent.schemas.results import (
    CellTypeConnectivityResult,
    CellTypeEdgeRecord,
    CompletenessMetadata,
    VerificationCheck,
    VerificationReport,
)


def _coalesce_label(row: dict[str, Any], field: str, unlabeled: str) -> str:
    """Resolve a single neuron's type label under the configured field policy."""
    if field == "auto":
        for col in ("cell_type", "hemibrain_type"):
            val = row.get(col)
            if val is not None and str(val).strip():
                return str(val)
        return unlabeled
    val = row.get(field)
    return str(val) if (val is not None and str(val).strip()) else unlabeled


def _build_label_map(
    adapter: ConnectomeAdapter,
    root_ids: list[int],
    spec: TypeAggregationSpec,
    context: SnapshotContext,
) -> dict[int, str]:
    """Map each root ID to its type label from annotations (empty input -> empty map)."""
    if not root_ids:
        return {}
    rows = adapter.query_annotations(EntityQuerySpec(root_ids=sorted(set(root_ids))), context)
    label_map: dict[int, str] = {}
    for row in rows:
        rid = row.get("root_id")
        if rid is None:
            continue
        label_map[int(rid)] = _coalesce_label(row, spec.type_field, spec.group_unannotated_as)
    return label_map


def _resolve_seed_neurons(
    adapter: ConnectomeAdapter,
    seed_cell_types: list[str],
    spec: TypeAggregationSpec,
    context: SnapshotContext,
) -> tuple[list[int], list[str], bool]:
    """Map seed type labels to constituent root IDs under the field policy."""
    resolved: set[int] = set()
    unresolved: list[str] = []
    for label in sorted(set(seed_cell_types)):
        if spec.type_field == "cell_type":
            selector = EntityQuerySpec(cell_types=[label])
        elif spec.type_field == "hemibrain_type":
            selector = EntityQuerySpec(hemibrain_types=[label])
        else:  # auto: union across both fields
            selector = EntityQuerySpec(cell_types=[label], hemibrain_types=[label])
        rows = adapter.query_annotations(selector, context)
        ids = sorted({int(r["root_id"]) for r in rows if r.get("root_id") is not None})
        if not ids:
            unresolved.append(label)
        resolved.update(ids)
    ordered = sorted(resolved)
    truncated = len(ordered) > spec.max_seed_neurons
    return ordered[: spec.max_seed_neurons], unresolved, truncated


def _aggregate(
    rows: list[dict[str, Any]],
    label_map: dict[int, str],
    spec: TypeAggregationSpec,
) -> tuple[list[CellTypeEdgeRecord], int, int]:
    """Aggregate per-(pair, neuropil) rows into deterministic type-to-type edges.

    Returns ``(records, candidate_type_count, unannotated_partner_count)``.
    """
    unlabeled = spec.group_unannotated_as
    restrict = set(spec.restrict_partner_cell_types)
    pair_total: dict[tuple[int, int], int] = defaultdict(int)
    pair_type: dict[tuple[int, int], tuple[str, str]] = {}
    type_total: dict[tuple[str, str], int] = defaultdict(int)
    type_np: dict[tuple[str, str], dict[str, int]] = defaultdict(lambda: defaultdict(int))
    type_nt: dict[tuple[str, str], dict[str, int]] = defaultdict(lambda: defaultdict(int))
    type_pre: dict[tuple[str, str], set[int]] = defaultdict(set)
    type_post: dict[tuple[str, str], set[int]] = defaultdict(set)
    unannotated_partners: set[int] = set()

    for row in rows:
        pre = int(row["pre_root_id"])
        post = int(row["post_root_id"])
        syn = int(row["syn_count"])
        if syn <= 0:
            continue
        pre_ct = label_map.get(pre, unlabeled)
        post_ct = label_map.get(post, unlabeled)
        partner, partner_label = (
            (post, post_ct) if spec.direction == "downstream" else (pre, pre_ct)
        )
        if restrict and partner_label not in restrict:
            continue
        if partner_label == unlabeled:
            unannotated_partners.add(partner)
        tkey = (pre_ct, post_ct)
        pair = (pre, post)
        pair_total[pair] += syn
        pair_type[pair] = tkey
        type_total[tkey] += syn
        type_np[tkey][str(row.get("neuropil") or "UNASSIGNED")] += syn
        nt_name = row.get("nt_type") or row.get("predicted_nt")
        if nt_name:
            type_nt[tkey][str(nt_name)] += syn
        type_pre[tkey].add(pre)
        type_post[tkey].add(post)

    type_pair_count: dict[tuple[str, str], int] = defaultdict(int)
    type_max_pair: dict[tuple[str, str], int] = defaultdict(int)
    for pair, syn_total in pair_total.items():
        tkey = pair_type[pair]
        type_pair_count[tkey] += 1
        type_max_pair[tkey] = max(type_max_pair[tkey], syn_total)

    records: list[CellTypeEdgeRecord] = []
    for tkey, total in type_total.items():
        if total < spec.min_type_total_synapses:
            continue
        pre_ct, post_ct = tkey
        pair_count = type_pair_count[tkey]
        nt_counts = type_nt[tkey]
        dominant_nt = None
        dominant_frac = None
        if nt_counts:
            dominant_nt = sorted(nt_counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
            dominant_frac = round(nt_counts[dominant_nt] / total, 6)
        records.append(
            CellTypeEdgeRecord(
                pre_cell_type=pre_ct,
                post_cell_type=post_ct,
                total_synapses=total,
                connected_pair_count=pair_count,
                distinct_pre_neurons=len(type_pre[tkey]),
                distinct_post_neurons=len(type_post[tkey]),
                mean_synapses_per_connected_pair=round(total / pair_count, 6),
                max_single_pair_synapses=type_max_pair[tkey],
                neuropil_breakdown=dict(sorted(type_np[tkey].items())),
                dominant_nt=dominant_nt,
                dominant_nt_fraction=dominant_frac,
            )
        )

    records.sort(key=lambda e: (-e.total_synapses, e.pre_cell_type, e.post_cell_type))
    return records, len(records), len(unannotated_partners)


class CellTypeConnectivityAnalyzer:
    """Deterministic cell-type-aggregated connectivity engine over a connectome adapter."""

    def __init__(self, adapter: ConnectomeAdapter) -> None:
        self.adapter = adapter

    def analyze(
        self,
        seed_cell_types: list[str],
        spec: TypeAggregationSpec,
        context: SnapshotContext,
    ) -> CellTypeConnectivityResult:
        seeds = sorted({ct for ct in seed_cell_types if ct and ct.strip()})
        warnings: list[str] = []
        if not seeds:
            return CellTypeConnectivityResult(
                direction=spec.direction,
                completeness=CompletenessMetadata(
                    total_candidate_edges=0,
                    returned_edges=0,
                    pagination_complete=True,
                    empty_result_reason="no_seed_cell_types_provided",
                ),
                warnings=["No seed cell types provided for aggregation."],
            )

        seed_ids, unresolved, seed_truncated = _resolve_seed_neurons(
            self.adapter, seeds, spec, context
        )
        if unresolved:
            warnings.append(
                f"{len(unresolved)} seed type(s) matched no neurons at this snapshot: {unresolved}."
            )
        if seed_truncated:
            warnings.append(
                f"Seed neuron set truncated to max_seed_neurons={spec.max_seed_neurons}; "
                "type totals are a lower bound."
            )
        if not seed_ids:
            return CellTypeConnectivityResult(
                seed_cell_types=seeds,
                direction=spec.direction,
                unresolved_seed_cell_types=unresolved,
                completeness=CompletenessMetadata(
                    total_candidate_edges=0,
                    returned_edges=0,
                    pagination_complete=True,
                    empty_result_reason="no_resolved_seed_neurons_for_cell_types",
                ),
                warnings=warnings,
            )

        rows, page_complete = self.adapter.query_edges(
            seed_ids,
            direction=spec.direction,
            context=context,
            min_synapses=spec.min_pair_synapses,
            neuropils=spec.neuropils or None,
            neurotransmitters=spec.neurotransmitters or None,
            limit=spec.max_underlying_pairs,
        )
        partner_ids = [
            int(r["post_root_id"]) if spec.direction == "downstream" else int(r["pre_root_id"])
            for r in rows
        ]
        label_map = _build_label_map(self.adapter, seed_ids + partner_ids, spec, context)
        edges, total_candidate_types, unannotated = _aggregate(rows, label_map, spec)

        truncated_by_top_k = len(edges) > spec.top_k_types
        kept = edges[: spec.top_k_types]
        empty_reason = None
        if not kept:
            empty_reason = (
                "no_type_edges_met_min_type_total_synapses_or_zero_connectivity_in_snapshot"
            )
        if not page_complete:
            warnings.append(
                "Underlying per-pair query hit its pagination/row limit; type totals may be a "
                "lower bound (increase max_underlying_pairs)."
            )

        return CellTypeConnectivityResult(
            seed_cell_types=seeds,
            direction=spec.direction,
            resolved_seed_neurons=seed_ids,
            unresolved_seed_cell_types=unresolved,
            edges=kept,
            unannotated_partner_neurons=unannotated,
            completeness=CompletenessMetadata(
                total_candidate_edges=total_candidate_types,
                returned_edges=len(kept),
                truncated_by_top_k=truncated_by_top_k,
                truncated_by_max_edges=seed_truncated or not page_complete,
                pagination_complete=page_complete,
                empty_result_reason=empty_reason,
            ),
            warnings=warnings,
        )


class IndependentTypeAggregationVerifier:
    """Recounts the type totals with its own code and compares.

    It asks the adapter for the same edges and annotations again, but the label lookup and the
    tally below are written separately from the analyzer, so a mistake in ``_aggregate`` or
    ``_build_label_map`` shows up here as a mismatch. It does share the adapter, so it cannot
    catch a fault in how the adapter reads the file.
    """

    @staticmethod
    def _recount(
        adapter: ConnectomeAdapter,
        rows: list[dict[str, Any]],
        spec: TypeAggregationSpec,
        context: SnapshotContext,
    ) -> dict[tuple[str, str], tuple[int, int]]:
        ids = sorted({int(r[k]) for r in rows for k in ("pre_root_id", "post_root_id")})
        columns = ["cell_type", "hemibrain_type"] if spec.type_field == "auto" else [spec.type_field]
        names: dict[int, str] = {}
        if ids:
            for ann in adapter.query_annotations(EntityQuerySpec(root_ids=ids), context):
                found = [str(ann[c]) for c in columns if ann.get(c) and str(ann[c]).strip()]
                if found:
                    names[int(ann["root_id"])] = found[0]
        weights: dict[tuple[int, int], int] = {}
        for r in rows:
            pair = (int(r["pre_root_id"]), int(r["post_root_id"]))
            weights[pair] = weights.get(pair, 0) + int(r["syn_count"])
        partner_side = 1 if spec.direction == "downstream" else 0
        wanted = spec.restrict_partner_cell_types
        tally: dict[tuple[str, str], tuple[int, int]] = {}
        for pair, weight in weights.items():
            types = tuple(names.get(n, spec.group_unannotated_as) for n in pair)
            if weight <= 0 or (wanted and types[partner_side] not in wanted):
                continue
            total, pairs = tally.get((types[0], types[1]), (0, 0))
            tally[(types[0], types[1])] = (total + weight, pairs + 1)
        return tally

    def verify(
        self,
        *,
        adapter: ConnectomeAdapter,
        result: CellTypeConnectivityResult,
        spec: TypeAggregationSpec,
        context: SnapshotContext,
    ) -> VerificationReport:
        checks: list[VerificationCheck] = []

        rows, page_complete = adapter.query_edges(
            result.resolved_seed_neurons,
            direction=spec.direction,
            context=context,
            min_synapses=spec.min_pair_synapses,
            neuropils=spec.neuropils or None,
            neurotransmitters=spec.neurotransmitters or None,
            limit=spec.max_underlying_pairs,
        )
        recount = self._recount(adapter, rows, spec, context)

        # 1. Sum consistency: every reported total matches independent re-derivation.
        sum_mismatches = [
            {
                "edge": f"{e.pre_cell_type}->{e.post_cell_type}",
                "reported": e.total_synapses,
                "recomputed": recount.get((e.pre_cell_type, e.post_cell_type), (0, 0))[0],
            }
            for e in result.edges
            if recount.get((e.pre_cell_type, e.post_cell_type), (0, 0))[0] != e.total_synapses
        ]
        checks.append(
            VerificationCheck(
                name="type_aggregation_sum_consistency",
                passed=not sum_mismatches,
                severity="error",
                message=(
                    "All reported type totals match independent re-derivation."
                    if not sum_mismatches
                    else f"{len(sum_mismatches)} type total(s) disagree with re-derivation."
                ),
                evidence={"mismatches": sum_mismatches[:10]},
            )
        )

        # 2. Pair-count consistency with independent re-derivation.
        pair_mismatches = [
            f"{e.pre_cell_type}->{e.post_cell_type}"
            for e in result.edges
            if recount.get((e.pre_cell_type, e.post_cell_type), (0, 0))[1] != e.connected_pair_count
        ]
        checks.append(
            VerificationCheck(
                name="type_aggregation_pair_count_consistency",
                passed=not pair_mismatches,
                severity="error",
                message=(
                    "Connected-pair counts match independent re-derivation."
                    if not pair_mismatches
                    else f"{len(pair_mismatches)} edge(s) have inconsistent pair counts."
                ),
                evidence={"edges": pair_mismatches[:10]},
            )
        )

        # 3. Aggregation lower-bound invariants (monotonicity and arithmetic).
        invariant_violations: list[str] = []
        for e in result.edges:
            label = f"{e.pre_cell_type}->{e.post_cell_type}"
            if e.total_synapses < e.max_single_pair_synapses:
                invariant_violations.append(f"{label}: total < max single pair")
            if e.total_synapses < e.connected_pair_count:
                invariant_violations.append(f"{label}: total < pair count (pairs carry >=1 syn)")
            if e.connected_pair_count > e.distinct_pre_neurons * e.distinct_post_neurons:
                invariant_violations.append(f"{label}: pair count exceeds pre*post neuron product")
            if (
                abs(e.mean_synapses_per_connected_pair * e.connected_pair_count - e.total_synapses)
                > 1e-3
            ):
                invariant_violations.append(f"{label}: mean*pairs != total")
            if e.total_synapses < spec.min_type_total_synapses:
                invariant_violations.append(f"{label}: below min_type_total_synapses")
        checks.append(
            VerificationCheck(
                name="type_aggregation_invariants",
                passed=not invariant_violations,
                severity="error",
                message=(
                    "Aggregation lower-bound and arithmetic invariants hold."
                    if not invariant_violations
                    else f"{len(invariant_violations)} aggregation invariant violation(s)."
                ),
                evidence={"violations": invariant_violations[:10]},
            )
        )

        # 4. Deterministic ordering (non-increasing total synapses).
        totals = [e.total_synapses for e in result.edges]
        ordered_ok = all(totals[i] >= totals[i + 1] for i in range(len(totals) - 1))
        checks.append(
            VerificationCheck(
                name="type_aggregation_deterministic_ordering",
                passed=ordered_ok,
                severity="error",
                message=(
                    "Edges are ranked by non-increasing total synapses."
                    if ordered_ok
                    else "Edge ordering is not monotonically non-increasing."
                ),
            )
        )

        # 5. Completeness (warning only; downgrades to PARTIAL).
        complete = (
            result.completeness.pagination_complete
            and page_complete
            and not result.completeness.truncated_by_top_k
            and not result.completeness.truncated_by_max_edges
        )
        checks.append(
            VerificationCheck(
                name="type_aggregation_completeness",
                passed=complete,
                severity="warning",
                message=(
                    "Aggregation is complete and untruncated."
                    if complete
                    else "Aggregation is truncated or paginated; totals are a lower bound."
                ),
            )
        )

        errors = [c.message for c in checks if not c.passed and c.severity == "error"]
        warnings = [c.message for c in checks if not c.passed and c.severity == "warning"]
        if errors:
            overall = ExecutionStatus.FAILED_VERIFICATION
        elif not result.edges and not result.resolved_seed_neurons:
            overall = ExecutionStatus.FAILED
        elif not complete:
            overall = ExecutionStatus.PARTIAL
        elif warnings or result.warnings:
            overall = ExecutionStatus.SUCCESS_WITH_WARNINGS
        else:
            overall = ExecutionStatus.SUCCESS

        return VerificationReport(
            overall_status=overall,
            checks=checks,
            warnings=warnings + result.warnings,
            errors=errors,
            negative_result_disambiguation=(
                result.completeness.empty_result_reason if not result.edges else None
            ),
        )
