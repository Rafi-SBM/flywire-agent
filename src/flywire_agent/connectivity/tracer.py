"""Deterministic multi-hop circuit traversal with strict synapse/edge separation."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

import networkx as nx

from flywire_agent.datasets.base import ConnectomeAdapter
from flywire_agent.schemas.common import SnapshotContext
from flywire_agent.schemas.plan import TraversalSpec
from flywire_agent.schemas.results import (
    ChemicalSynapseRecord,
    CompletenessMetadata,
    ConnectivityResult,
    EdgeRecord,
)


class Tracer:
    """Deterministic, bounded multi-hop connectivity traversal engine."""

    def __init__(self, adapter: ConnectomeAdapter) -> None:
        self.adapter = adapter

    def trace(
        self,
        seed_root_ids: list[int],
        spec: TraversalSpec,
        context: SnapshotContext,
    ) -> ConnectivityResult:
        # Stable sorted unique seeds
        seeds = sorted({int(r) for r in seed_root_ids})
        if not seeds:
            return ConnectivityResult(
                seed_root_ids=[],
                node_ids=[],
                edges=[],
                completeness=CompletenessMetadata(
                    total_candidate_edges=0,
                    returned_edges=0,
                    pagination_complete=True,
                    empty_result_reason="no_resolved_seed_root_ids",
                ),
                warnings=["No resolved seed root IDs available for traversal."],
            )

        if spec.mode == "common_partners":
            return self._trace_common_partners(seeds, spec, context)

        aggregated_edges: dict[tuple[int, int, int], EdgeRecord] = {}
        visited_frontier: set[int] = set(seeds)
        current_frontier = list(seeds)
        all_nodes: set[int] = set(seeds)
        pagination_complete = True
        truncated_top_k = False
        truncated_max_edges = False
        truncated_max_nodes = False
        total_candidates = 0

        direction = "both" if spec.mode == "shortest_paths" else spec.mode

        for hop in range(1, spec.hops + 1):
            if not current_frontier:
                break
            raw_rows, page_complete = self.adapter.query_edges(
                current_frontier,
                direction=direction,
                context=context,
                min_synapses=spec.min_synapses,
                min_cleft_score=spec.min_cleft_score,
                neuropils=spec.neuropils or None,
                neurotransmitters=spec.neurotransmitters or None,
                min_nt_confidence=spec.min_nt_confidence,
                partner_cell_types=spec.partner_cell_types or None,
                limit=spec.max_edges,
            )
            if not page_complete:
                pagination_complete = False

            # Aggregate per (pre, post) across neuropils cleanly
            pair_groups: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
            for row in raw_rows:
                pair_groups[(int(row["pre_root_id"]), int(row["post_root_id"]))].append(row)

            hop_edges: list[EdgeRecord] = []
            for (pre, post), group in pair_groups.items():
                total_syn = sum(int(r["syn_count"]) for r in group)
                if total_syn < spec.min_synapses:
                    continue
                np_breakdown: dict[str, int] = defaultdict(int)
                for r in group:
                    np_name = str(r.get("neuropil") or "UNASSIGNED")
                    np_breakdown[np_name] += int(r["syn_count"])
                cleft_vals = [
                    float(r["mean_cleft_score"])
                    for r in group
                    if r.get("mean_cleft_score") is not None
                ]
                nt_confs = [float(r["nt_conf"]) for r in group if r.get("nt_conf") is not None]
                nt_types = [str(r["nt_type"]) for r in group if r.get("nt_type")]
                hop_edges.append(
                    EdgeRecord(
                        pre_root_id=pre,
                        post_root_id=post,
                        hop=hop,
                        synapse_count=total_syn,
                        neuropil_breakdown=dict(sorted(np_breakdown.items())),
                        pre_cell_type=group[0].get("pre_cell_type"),
                        post_cell_type=group[0].get("post_cell_type"),
                        predicted_nt=nt_types[0] if nt_types else None,
                        predicted_nt_conf=sum(nt_confs) / len(nt_confs) if nt_confs else None,
                        mean_cleft_score=sum(cleft_vals) / len(cleft_vals) if cleft_vals else None,
                    )
                )

            # Deterministic sort and tie-break: (-synapse_count, pre_root_id, post_root_id, hop)
            hop_edges.sort(key=lambda e: (-e.synapse_count, e.pre_root_id, e.post_root_id, e.hop))
            total_candidates += len(hop_edges)
            if len(hop_edges) > spec.top_k:
                truncated_top_k = True
                hop_edges = hop_edges[: spec.top_k]

            next_frontier: set[int] = set()
            for edge in hop_edges:
                if len(aggregated_edges) >= spec.max_edges:
                    truncated_max_edges = True
                    break
                # Prevent duplicate (pre, post) across hops; keep earliest hop discovery
                already_seen_pair = any(
                    (k[0] == edge.pre_root_id and k[1] == edge.post_root_id)
                    for k in aggregated_edges
                )
                if already_seen_pair:
                    continue
                if len(all_nodes | {edge.pre_root_id, edge.post_root_id}) > spec.max_nodes:
                    truncated_max_nodes = True
                    break
                aggregated_edges[(edge.pre_root_id, edge.post_root_id, edge.hop)] = edge
                all_nodes.add(edge.pre_root_id)
                all_nodes.add(edge.post_root_id)
                for candidate_node in (edge.pre_root_id, edge.post_root_id):
                    if candidate_node not in visited_frontier:
                        next_frontier.add(candidate_node)
            visited_frontier.update(next_frontier)
            current_frontier = sorted(next_frontier)

        final_edges = sorted(
            aggregated_edges.values(),
            key=lambda e: (e.hop, -e.synapse_count, e.pre_root_id, e.post_root_id),
        )

        shortest_paths: list[list[int]] = []
        if spec.mode == "shortest_paths" and spec.target_root_ids:
            shortest_paths = self._compute_shortest_paths(
                seeds, sorted(set(spec.target_root_ids)), final_edges
            )

        raw_synapses: list[ChemicalSynapseRecord] = []
        if spec.include_raw_synapses and final_edges:
            coord_meta = self.adapter.get_coordinate_metadata()
            pre_ids = sorted({e.pre_root_id for e in final_edges})
            post_ids = sorted({e.post_root_id for e in final_edges})
            syn_rows, syn_complete = self.adapter.query_raw_synapses(
                pre_ids, post_ids, context, limit=spec.max_edges
            )
            if not syn_complete:
                pagination_complete = False
            for r in syn_rows:
                raw_synapses.append(
                    ChemicalSynapseRecord(
                        synapse_id=str(r["synapse_id"]),
                        pre_root_id=int(r["pre_root_id"]),
                        post_root_id=int(r["post_root_id"]),
                        x=float(r["x"]),
                        y=float(r["y"]),
                        z=float(r["z"]),
                        coordinate_metadata=coord_meta,
                        cleft_score=r.get("cleft_score"),
                        neuropil=r.get("neuropil"),
                        predicted_nt=r.get("predicted_nt"),
                        nt_confidence=r.get("nt_confidence"),
                    )
                )

        empty_reason = None
        if not final_edges:
            empty_reason = "no_edges_matched_filters_or_zero_connectivity_in_snapshot"

        return ConnectivityResult(
            seed_root_ids=seeds,
            node_ids=sorted(all_nodes),
            edges=final_edges,
            raw_synapses=raw_synapses,
            shortest_paths=shortest_paths,
            completeness=CompletenessMetadata(
                total_candidate_edges=total_candidates,
                returned_edges=len(final_edges),
                truncated_by_top_k=truncated_top_k,
                truncated_by_max_edges=truncated_max_edges,
                truncated_by_max_nodes=truncated_max_nodes,
                pagination_complete=pagination_complete,
                empty_result_reason=empty_reason,
            ),
        )

    def _trace_common_partners(
        self,
        seeds: list[int],
        spec: TraversalSpec,
        context: SnapshotContext,
    ) -> ConnectivityResult:
        per_seed_partners: list[set[int]] = []
        all_edges: dict[tuple[int, int, int], EdgeRecord] = {}
        pagination_complete = True
        for seed in seeds:
            sub = self.trace(
                [seed],
                spec.model_copy(update={"mode": "downstream", "hops": 1}),
                context,
            )
            if not sub.completeness.pagination_complete:
                pagination_complete = False
            partners = {e.post_root_id for e in sub.edges}
            per_seed_partners.append(partners)
            for e in sub.edges:
                all_edges[(e.pre_root_id, e.post_root_id, e.hop)] = e

        common = sorted(set.intersection(*per_seed_partners)) if per_seed_partners else []
        common_set = set(common)
        filtered_edges = sorted(
            [e for e in all_edges.values() if e.post_root_id in common_set],
            key=lambda e: (-e.synapse_count, e.pre_root_id, e.post_root_id),
        )
        nodes = sorted(set(seeds) | common_set)
        return ConnectivityResult(
            seed_root_ids=seeds,
            node_ids=nodes,
            edges=filtered_edges,
            common_partners=common,
            completeness=CompletenessMetadata(
                total_candidate_edges=len(all_edges),
                returned_edges=len(filtered_edges),
                pagination_complete=pagination_complete,
                empty_result_reason=None if filtered_edges else "no_common_partners_found",
            ),
        )

    @staticmethod
    def _compute_shortest_paths(
        sources: list[int],
        targets: list[int],
        edges: list[EdgeRecord],
    ) -> list[list[int]]:
        graph = nx.DiGraph()
        for e in edges:
            graph.add_edge(e.pre_root_id, e.post_root_id, synapse_count=e.synapse_count)
        paths: list[list[int]] = []
        for src in sources:
            for tgt in targets:
                if src in graph and tgt in graph:
                    try:
                        p = nx.shortest_path(graph, source=src, target=tgt)
                        paths.append([int(n) for n in p])
                    except nx.NetworkXNoPath:
                        continue
        paths.sort()
        return paths
