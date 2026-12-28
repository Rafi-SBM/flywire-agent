"""Independent reference computation directly on raw Zenodo proofread_connections_783.feather.

Does NOT import or call any flywire_agent resolver, tracer, or adapter code.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow.feather as feather
from benchmarks.bio_queries import BioBenchmarkTask


class IndependentBioReference:
    """Ground-truth reference engine reading raw Zenodo v783 files directly via PyArrow/Pandas."""

    def __init__(self, data_dir: Path | str = Path("data/flywire_v783")) -> None:
        self.data_dir = Path(data_dir)
        self._conn_df: pd.DataFrame | None = None
        self._valid_roots: set[int] | None = None

    def _load(self) -> tuple[pd.DataFrame, set[int]]:
        if self._conn_df is None or self._valid_roots is None:
            conn_path = self.data_dir / "proofread_connections_783.feather"
            roots_path = self.data_dir / "proofread_root_ids_783.npy"
            if not conn_path.exists() or not roots_path.exists():
                raise FileNotFoundError(
                    f"Required biological files missing in {self.data_dir}. "
                    "Run scripts/download_v783_annotations.py first."
                )
            tbl = feather.read_table(conn_path)
            self._conn_df = tbl.to_pandas()
            self._valid_roots = {int(x) for x in np.load(roots_path)}
        return self._conn_df, self._valid_roots

    def evaluate_ground_truth(self, task: BioBenchmarkTask) -> dict[str, Any]:
        df, valid_roots = self._load()
        spec = task.plan.traversal
        seeds = sorted({int(r) for r in task.plan.entities.root_ids})
        valid_seeds = [s for s in seeds if s in valid_roots]

        if task.expects_rejection or not valid_seeds:
            return {
                "task_id": task.task_id,
                "invalid_query": True,
                "valid_seeds": valid_seeds,
                "edges": {},
                "top_k_partners": [],
            }

        if spec.min_cleft_score is not None and "cleft_score" not in df.columns:
            return {
                "task_id": task.task_id,
                "invalid_query": True,
                "valid_seeds": valid_seeds,
                "edges": {},
                "top_k_partners": [],
            }

        if spec.mode == "common_partners":
            per_seed_partners: list[set[int]] = []
            edge_map: dict[tuple[int, int, int], int] = {}
            for s in valid_seeds:
                sub = df[df["pre_pt_root_id"] == s]
                grouped = sub.groupby(["pre_pt_root_id", "post_pt_root_id"], as_index=False)["syn_count"].sum()
                grouped = grouped[grouped["syn_count"] >= spec.min_synapses]
                grouped = grouped.sort_values(
                    by=["syn_count", "pre_pt_root_id", "post_pt_root_id"],
                    ascending=[False, True, True],
                ).head(spec.top_k)
                partners = {int(r["post_pt_root_id"]) for _, r in grouped.iterrows()}
                per_seed_partners.append(partners)
                for _, r in grouped.iterrows():
                    edge_map[(int(r["pre_pt_root_id"]), int(r["post_pt_root_id"]), 1)] = int(r["syn_count"])
            common = set.intersection(*per_seed_partners) if per_seed_partners else set()
            filtered = {k: v for k, v in edge_map.items() if k[1] in common}
            return {
                "task_id": task.task_id,
                "invalid_query": False,
                "valid_seeds": valid_seeds,
                "edges": filtered,
                "top_k_partners": sorted(common),
            }

        # Standard 1-hop or multi-hop BFS matching identical aggregation semantics
        frontier = list(valid_seeds)
        visited: set[int] = set(valid_seeds)
        edges: dict[tuple[int, int, int], int] = {}
        seen_pairs: set[tuple[int, int]] = set()
        for hop in range(1, spec.hops + 1):
            if not frontier:
                break
            if spec.mode == "downstream":
                sub = df[df["pre_pt_root_id"].isin(frontier)]
            elif spec.mode == "upstream":
                sub = df[df["post_pt_root_id"].isin(frontier)]
            else:
                sub = df[df["pre_pt_root_id"].isin(frontier) | df["post_pt_root_id"].isin(frontier)]

            grouped = sub.groupby(["pre_pt_root_id", "post_pt_root_id"], as_index=False)["syn_count"].sum()
            grouped = grouped[grouped["syn_count"] >= spec.min_synapses]
            grouped = grouped.sort_values(
                by=["syn_count", "pre_pt_root_id", "post_pt_root_id"],
                ascending=[False, True, True],
            ).head(spec.top_k)

            next_frontier: set[int] = set()
            for _, row in grouped.iterrows():
                pre, post, syn = int(row["pre_pt_root_id"]), int(row["post_pt_root_id"]), int(row["syn_count"])
                if (pre, post) in seen_pairs:
                    continue
                seen_pairs.add((pre, post))
                edges[(pre, post, hop)] = syn
                for node in (pre, post):
                    if node not in visited:
                        next_frontier.add(node)
            visited.update(next_frontier)
            frontier = sorted(next_frontier)

        partner_totals: dict[int, int] = defaultdict(int)
        seed_set = set(valid_seeds)
        for (pre, post, _hop), syn in edges.items():
            if pre not in seed_set:
                partner_totals[pre] += syn
            if post not in seed_set:
                partner_totals[post] += syn
        top_partners = [p for p, _ in sorted(partner_totals.items(), key=lambda kv: (-kv[1], kv[0]))]
        return {
            "task_id": task.task_id,
            "invalid_query": False,
            "valid_seeds": valid_seeds,
            "edges": edges,
            "top_k_partners": top_partners,
        }
