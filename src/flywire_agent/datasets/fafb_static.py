"""Offline static-release adapter for FlyWire FAFB v783 public downloads.

Reads verified static tables (e.g., Supplemental_file1_neuron_annotations.tsv and
Zenodo proofread_connections_783.feather / parquet / csv) via DuckDB & PyArrow
without touching interactive web portals or requiring CAVE credentials.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from flywire_agent.datasets.base import (
    ConnectomeAdapter,
    LineageLookupResult,
    SkeletonData,
    SnapshotInfo,
)
from flywire_agent.datasets.errors import SchemaValidationError, SnapshotUnavailableError
from flywire_agent.schemas.common import SnapshotContext
from flywire_agent.schemas.plan import EntityQuerySpec
from flywire_agent.storage.cache import LocalCache

REQUIRED_ANNOTATION_COLS = {"root_id", "supervoxel_id", "cell_type", "super_class"}


class StaticFlyWireAdapter(ConnectomeAdapter):
    """Read-only adapter over locally cached FlyWire static release files (v783)."""

    def __init__(
        self,
        context: SnapshotContext,
        *,
        data_dir: Path | str = Path("data/flywire_v783"),
        cache: LocalCache | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        super().__init__(context, cache=cache, timeout_seconds=timeout_seconds)
        self.data_dir = Path(data_dir)
        self._annotations_path = self._find_first(
            [
                "Supplemental_file1_neuron_annotations.tsv",
                "neuron_annotations.parquet",
                "neuron_annotations.tsv",
                "classification.csv",
            ]
        )
        self._connections_path = self._find_first(
            [
                "proofread_connections_783.feather",
                "proofread_connections_783.parquet",
                "connections.parquet",
                "connections.csv",
            ]
        )
        self._skeleton_dir = (
            self.data_dir / "skeletons" if (self.data_dir / "skeletons").is_dir() else None
        )
        self._skeleton_parquet = self._find_first(
            ["sk_lod1_783_healed_ds2.parquet", "skeletons_783.parquet", "skeletons.parquet"]
        )
        self._annotations_df: pd.DataFrame | None = None
        self._ct_map: dict[int, str | None] | None = None
        self._nt_map: dict[int, tuple[str | None, float | None]] | None = None
        self._duck_con: duckdb.DuckDBPyConnection | None = None
        self._conn_rel_cache: tuple[str, dict[str, str]] | None = None

    def active_capabilities(self) -> dict[str, bool]:
        has_conn = self._connections_path is not None
        has_cleft = False
        if has_conn:
            _, cmap = self._connections_relation_sql()
            has_cleft = cmap.get("cleft", "NULL") != "NULL"
        return {
            "synapses": has_conn,
            "cleft_scores": has_cleft,
            "neurotransmitters": self._annotations_path is not None,
            "skeletons": (self._skeleton_dir is not None or self._skeleton_parquet is not None),
            "lineage": False,
        }

    def _find_first(self, candidates: list[str]) -> Path | None:
        for name in candidates:
            p = self.data_dir / name
            if p.exists():
                return p
        return None

    def _load_annotations(self) -> pd.DataFrame:
        if self._annotations_df is not None:
            return self._annotations_df
        if self._annotations_path is None:
            raise SnapshotUnavailableError(
                f"Static annotation file not found under '{self.data_dir}'. "
                "Download Supplemental_file1_neuron_annotations.tsv from "
                "flyconnectome/flywire_annotations."
            )
        p = self._annotations_path
        if p.suffix == ".parquet":
            df = pd.read_parquet(p)
        elif p.suffix == ".tsv":
            df = pd.read_csv(p, sep="\t", low_memory=False)
        else:
            df = pd.read_csv(p, low_memory=False)
        missing = REQUIRED_ANNOTATION_COLS - set(df.columns)
        if missing:
            raise SchemaValidationError(
                f"Static annotations file {p} missing required columns: {sorted(missing)}"
            )
        df["root_id"] = pd.to_numeric(df["root_id"], errors="coerce").astype("Int64")
        if "supervoxel_id" in df.columns:
            df["supervoxel_id"] = pd.to_numeric(df["supervoxel_id"], errors="coerce").astype("Int64")
        self._annotations_df = df

        valid_rows = df.dropna(subset=["root_id"])
        rids = [int(x) for x in valid_rows["root_id"].tolist()]
        cts = [None if pd.isna(v) else str(v) for v in valid_rows["cell_type"].tolist()]
        self._ct_map = dict(zip(rids, cts, strict=True))
        if "top_nt" in valid_rows.columns:
            nts = [None if pd.isna(v) else str(v) for v in valid_rows["top_nt"].tolist()]
            confs = (
                [None if pd.isna(v) else float(v) for v in valid_rows["top_nt_conf"].tolist()]
                if "top_nt_conf" in valid_rows.columns
                else [None] * len(rids)
            )
            self._nt_map = {
                rid: (nt, conf) for rid, nt, conf in zip(rids, nts, confs, strict=True)
            }
        else:
            self._nt_map = {}
        return df

    def discover_snapshots(self) -> list[SnapshotInfo]:
        available = self._annotations_path is not None
        return [
            SnapshotInfo(
                version=783,
                utc_timestamp=datetime(2023, 10, 1, 0, 0, tzinfo=UTC),
                release_tag="v783-static",
                available=available,
                notes=f"Local static release directory: {self.data_dir}",
            )
        ]

    def validate_snapshot(self, context: SnapshotContext) -> SnapshotInfo:
        version = context.materialization_version or 783
        if version != 783:
            raise SnapshotUnavailableError(
                f"StaticFlyWireAdapter only contains v783 archive; requested snapshot {version} "
                "is unavailable without silent fallback."
            )
        if self._annotations_path is None and self._connections_path is None:
            raise SnapshotUnavailableError(
                f"No v783 static release files found in '{self.data_dir}'."
            )
        return self.discover_snapshots()[0]

    def resolve_root_lineage(
        self,
        root_id: int,
        source_materialization: int | None,
        target_materialization: int | None,
    ) -> LineageLookupResult:
        src = source_materialization or 783
        tgt = target_materialization or 783
        if tgt != 783:
            return LineageLookupResult(
                source_root_id=root_id,
                source_materialization=src,
                target_materialization=tgt,
                is_valid_at_target=False,
                snapshot_unavailable=True,
                relation_hint="unavailable",
            )
        if src != tgt:
            return LineageLookupResult(
                source_root_id=root_id,
                source_materialization=src,
                target_materialization=tgt,
                is_valid_at_target=False,
                snapshot_unavailable=True,
                relation_hint="unavailable",
                lineage_events=[
                    "cross_version_lineage_requires_live_cave_or_archived_lineage_table"
                ],
            )
        df = self._load_annotations()
        exists = bool((df["root_id"] == root_id).any())
        return LineageLookupResult(
            source_root_id=root_id,
            source_materialization=src,
            target_materialization=tgt,
            is_valid_at_target=exists,
            candidate_root_ids=[root_id] if exists else [],
            overlap_scores={root_id: 1.0} if exists else {},
            relation_hint="unchanged" if exists else "missing",
        )

    def lookup_supervoxel(self, supervoxel_id: int, context: SnapshotContext) -> int | None:
        self.validate_snapshot(context)
        df = self._load_annotations()
        hits = df.loc[df["supervoxel_id"] == supervoxel_id, "root_id"].dropna()
        if hits.empty:
            return None
        return int(hits.iloc[0])

    def query_annotations(
        self,
        entity_spec: EntityQuerySpec,
        context: SnapshotContext,
    ) -> list[dict[str, Any]]:
        self.validate_snapshot(context)
        df = self._load_annotations()
        mask = pd.Series(False, index=df.index)
        if entity_spec.root_ids:
            mask |= df["root_id"].isin(entity_spec.root_ids)
        if entity_spec.supervoxel_ids:
            mask |= df["supervoxel_id"].isin(entity_spec.supervoxel_ids)
        if entity_spec.cell_types:
            mask |= df["cell_type"].isin(entity_spec.cell_types)
        if entity_spec.hemibrain_types and "hemibrain_type" in df.columns:
            mask |= df["hemibrain_type"].isin(entity_spec.hemibrain_types)
        if entity_spec.annotation_filters:
            fmask = pd.Series(True, index=df.index)
            for col, val in entity_spec.annotation_filters.items():
                if col not in df.columns:
                    fmask &= False
                else:
                    fmask &= df[col].astype(str) == val
            mask |= fmask
        sub = df.loc[mask].copy()
        self.log_request("static_query_annotations", {"matched": len(sub)})
        records: list[dict[str, Any]] = []
        for rec in sub.to_dict(orient="records"):
            cleaned = {
                str(k): (None if pd.isna(v) else v)
                for k, v in rec.items()
            }
            records.append(cleaned)
        return records

    def _connections_relation_sql(self) -> tuple[str, dict[str, str]]:
        if self._conn_rel_cache is not None:
            return self._conn_rel_cache
        assert self._connections_path is not None
        p = self._connections_path
        if self._duck_con is None:
            self._duck_con = duckdb.connect()
        if p.suffix == ".feather":
            import pyarrow.feather as feather

            tbl = feather.read_table(p, memory_map=True)
            cols = set(tbl.column_names)
            self._duck_con.register("conn_tbl", tbl)
            rel = "conn_tbl"
        elif p.suffix == ".parquet":
            rel = f"read_parquet('{p.as_posix()}')"
            cols = set(self._duck_con.execute(f"SELECT * FROM {rel} LIMIT 0").df().columns)
        else:
            rel = f"read_csv_auto('{p.as_posix()}')"
            cols = set(self._duck_con.execute(f"SELECT * FROM {rel} LIMIT 0").df().columns)

        pre_col = next((c for c in ("pre_pt_root_id", "pre_root_id", "pre") if c in cols), None)
        post_col = next((c for c in ("post_pt_root_id", "post_root_id", "post") if c in cols), None)
        syn_col = next((c for c in ("syn_count", "weight", "size") if c in cols), None)
        if not (pre_col and post_col and syn_col):
            raise SchemaValidationError(
                f"Connections file {p} missing required pre/post/synapse columns; found {sorted(cols)}"
            )
        cleft_col = next(
            (c for c in ("cleft_score", "mean_cleft_score", "avg_cleft_score") if c in cols),
            "NULL",
        )
        nt_col = next((c for c in ("nt_type", "top_nt", "dominant_nt") if c in cols), "NULL")
        self._conn_rel_cache = (
            rel,
            {
                "pre": pre_col,
                "post": post_col,
                "syn": syn_col,
                "neuropil": "neuropil" if "neuropil" in cols else "NULL",
                "nt": nt_col,
                "cleft": cleft_col,
            },
        )
        return self._conn_rel_cache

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
        self.validate_snapshot(context)
        if self._connections_path is None:
            raise SnapshotUnavailableError(
                f"Static connections file not found in '{self.data_dir}'. "
                "Download proofread_connections_783.feather from Zenodo record 10676866."
            )
        if not root_ids:
            return [], True
        rel, cmap = self._connections_relation_sql()
        assert self._duck_con is not None
        if min_cleft_score is not None and cmap["cleft"] == "NULL":
            raise SchemaValidationError(
                "min_cleft_score requested, but static connections table has no cleft_score column; "
                "refusing to silently drop filter."
            )
        id_list = ",".join(str(int(r)) for r in root_ids)
        if direction == "downstream":
            dir_clause = f"TRY_CAST({cmap['pre']} AS BIGINT) IN ({id_list})"
        elif direction == "upstream":
            dir_clause = f"TRY_CAST({cmap['post']} AS BIGINT) IN ({id_list})"
        else:
            dir_clause = (
                f"(TRY_CAST({cmap['pre']} AS BIGINT) IN ({id_list}) "
                f"OR TRY_CAST({cmap['post']} AS BIGINT) IN ({id_list}))"
            )

        params: list[Any] = []
        where_parts = [dir_clause]
        if min_cleft_score is not None and cmap["cleft"] != "NULL":
            where_parts.append(f"TRY_CAST({cmap['cleft']} AS DOUBLE) >= ?")
            params.append(float(min_cleft_score))
        if neuropils:
            if cmap["neuropil"] == "NULL":
                raise SchemaValidationError("neuropils filter requested, but table has no neuropil column.")
            placeholders = ",".join("?" for _ in neuropils)
            where_parts.append(f"CAST({cmap['neuropil']} AS VARCHAR) IN ({placeholders})")
            params.extend(neuropils)
        if neurotransmitters and cmap["nt"] != "NULL":
            placeholders_nt = ",".join("?" for _ in neurotransmitters)
            where_parts.append(f"LOWER(CAST({cmap['nt']} AS VARCHAR)) IN ({placeholders_nt})")
            params.extend(n.lower() for n in neurotransmitters)

        sql = (
            f"WITH base AS ("
            f"SELECT TRY_CAST({cmap['pre']} AS BIGINT) AS pre_root_id, "
            f"TRY_CAST({cmap['post']} AS BIGINT) AS post_root_id, "
            f"TRY_CAST({cmap['syn']} AS INTEGER) AS syn_count, "
            f"{cmap['neuropil']} AS neuropil, "
            f"{cmap['nt']} AS nt_type, "
            f"{cmap['cleft']} AS mean_cleft_score "
            f"FROM {rel} WHERE {' AND '.join(where_parts)}"
            f"), pairs AS ("
            f"SELECT pre_root_id, post_root_id, SUM(syn_count) AS total_syn "
            f"FROM base GROUP BY pre_root_id, post_root_id "
            f"HAVING SUM(syn_count) >= ? "
            f"ORDER BY total_syn DESC, pre_root_id ASC, post_root_id ASC LIMIT ?"
            f") "
            f"SELECT b.pre_root_id, b.post_root_id, b.syn_count, b.neuropil, b.nt_type, b.mean_cleft_score "
            f"FROM base b INNER JOIN pairs p "
            f"ON b.pre_root_id = p.pre_root_id AND b.post_root_id = p.post_root_id "
            f"ORDER BY p.total_syn DESC, b.pre_root_id ASC, b.post_root_id ASC, b.syn_count DESC"
        )
        params.append(int(min_synapses))
        params.append(int(limit) + 1)
        rows = self._duck_con.execute(sql, params).fetchdf().to_dict(orient="records")
        ordered_pairs: list[tuple[Any, Any]] = []
        seen_ordered: set[tuple[Any, Any]] = set()
        for r in rows:
            pre_v = r.get("pre_root_id")
            post_v = r.get("post_root_id")
            if pre_v is None or post_v is None:
                continue
            pair = (pre_v, post_v)
            if pair not in seen_ordered:
                seen_ordered.add(pair)
                ordered_pairs.append(pair)
        complete = len(ordered_pairs) <= limit
        kept_pairs = ordered_pairs[:limit]
        kept_set = set(kept_pairs)
        trimmed = [
            {str(k): (None if pd.isna(v) else v) for k, v in r.items()}
            for r in rows
            if (r.get("pre_root_id"), r.get("post_root_id")) in kept_set
        ]

        # Enrich cell types and NT metadata from annotations if present
        if self._annotations_path is not None and trimmed:
            self._load_annotations()
            ct_map = self._ct_map or {}
            nt_map = self._nt_map or {}
            filtered: list[dict[str, Any]] = []
            pct_set = set(partner_cell_types or [])
            nt_filter_set = {n.lower() for n in (neurotransmitters or [])}
            seed_set = set(root_ids)
            for row in trimmed:
                pre = int(str(row["pre_root_id"]))
                post = int(str(row["post_root_id"]))
                row["pre_cell_type"] = ct_map.get(pre)
                row["post_cell_type"] = ct_map.get(post)
                if not row.get("nt_type") and pre in nt_map:
                    row["nt_type"] = nt_map[pre][0]
                    row["nt_conf"] = nt_map[pre][1]
                elif row.get("nt_conf") is None and pre in nt_map:
                    row["nt_conf"] = nt_map[pre][1]
                if nt_filter_set:
                    nt_val = str(row.get("nt_type") or "").lower()
                    if nt_val not in nt_filter_set:
                        continue
                if min_nt_confidence is not None:
                    conf_val = row.get("nt_conf")
                    if conf_val is None or float(str(conf_val)) < min_nt_confidence:
                        continue
                if pct_set:
                    partner_ct = row["post_cell_type"] if pre in seed_set else row["pre_cell_type"]
                    if partner_ct not in pct_set:
                        continue
                filtered.append(row)
            trimmed = filtered

        self.log_request("static_query_edges", {"returned": len(trimmed), "complete": complete})
        return trimmed, complete

    def query_raw_synapses(
        self,
        pre_root_ids: list[int],
        post_root_ids: list[int],
        context: SnapshotContext,
        limit: int = 5000,
    ) -> tuple[list[dict[str, Any]], bool]:
        self.validate_snapshot(context)
        return [], True

    def _has_annotated_soma(self, root_id: int) -> tuple[bool, str | None]:
        if self._annotations_path is None:
            return False, None
        df = self._load_annotations()
        sub = df.loc[df["root_id"] == root_id]
        if sub.empty:
            return False, None
        row = sub.iloc[0]
        has_soma = (
            ("soma_x" in sub.columns and not pd.isna(row.get("soma_x")))
            or ("nucleus_id" in sub.columns and not pd.isna(row.get("nucleus_id")))
        )
        status = None if ("status" not in sub.columns or pd.isna(row.get("status"))) else str(row.get("status"))
        return bool(has_soma), status

    def get_skeleton(self, root_id: int, context: SnapshotContext) -> SkeletonData | None:
        self.validate_snapshot(context)
        ann_soma, ann_status = self._has_annotated_soma(root_id)
        if self._skeleton_dir is not None:
            swc_path = self._skeleton_dir / f"{root_id}.swc"
            if swc_path.exists():
                nodes: list[dict[str, Any]] = []
                for line in swc_path.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    parts = line.split()
                    if len(parts) < 7:
                        continue
                    nodes.append(
                        {
                            "node_id": int(parts[0]),
                            "type": int(parts[1]),
                            "x": float(parts[2]),
                            "y": float(parts[3]),
                            "z": float(parts[4]),
                            "radius": float(parts[5]),
                            "parent_id": int(parts[6]),
                        }
                    )
                has_soma = ann_soma or any(n.get("type") == 1 for n in nodes)
                return SkeletonData(
                    root_id=root_id,
                    nodes=nodes,
                    coordinate_units="nm",
                    has_soma=has_soma,
                    proofreading_status=ann_status,
                )
        if self._skeleton_parquet is not None:
            if self._duck_con is None:
                self._duck_con = duckdb.connect()
            cols = set(
                self._duck_con.execute(
                    f"SELECT * FROM read_parquet('{self._skeleton_parquet.as_posix()}') LIMIT 0"
                )
                .df()
                .columns
            )
            id_col = "root_id" if "root_id" in cols else ("id" if "id" in cols else None)
            if id_col is not None and {"node_id", "parent_id", "x", "y", "z"}.issubset(cols):
                df = self._duck_con.execute(
                    f"SELECT * FROM read_parquet('{self._skeleton_parquet.as_posix()}') WHERE {id_col} = ?",
                    [int(root_id)],
                ).fetchdf()
                if not df.empty:
                    nodes = [
                        {
                            "node_id": int(r["node_id"]),
                            "parent_id": int(r["parent_id"]),
                            "x": float(r["x"]),
                            "y": float(r["y"]),
                            "z": float(r["z"]),
                            "radius": float(r["radius"]) if "radius" in r and not pd.isna(r["radius"]) else 0.5,
                        }
                        for r in df.to_dict(orient="records")
                    ]
                    return SkeletonData(
                        root_id=root_id,
                        nodes=nodes,
                        coordinate_units="nm",
                        has_soma=ann_soma,
                        proofreading_status=ann_status,
                    )
        return None

    def get_reference_morphology_stats(
        self,
        stratum_key: str,
        stratify_by: str,
        context: SnapshotContext,
    ) -> dict[str, Any]:
        # Never return fabricated hardcoded priors for static biological data;
        # return n=0 unless empirical reference stats JSON is present.
        stats_path = self.data_dir / "morphology_reference_stats.json"
        if stats_path.exists():
            import json

            data = json.loads(stats_path.read_text(encoding="utf-8"))
            if stratum_key in data:
                return dict(data[stratum_key])
        return {"mean_cable_um": None, "std_cable_um": None, "n": 0}
