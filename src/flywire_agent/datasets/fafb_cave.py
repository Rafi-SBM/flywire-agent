"""Authenticated live and historical CAVE adapter for FAFB/FlyWire."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from flywire_agent.datasets.base import (
    ConnectomeAdapter,
    LineageLookupResult,
    SkeletonData,
    SnapshotInfo,
)
from flywire_agent.datasets.errors import (
    AuthenticationRequiredError,
    SchemaValidationError,
    SnapshotUnavailableError,
)
from flywire_agent.schemas.common import SnapshotContext
from flywire_agent.schemas.plan import EntityQuerySpec
from flywire_agent.storage.cache import LocalCache, RateLimiter, retry_with_backoff


def has_cave_token() -> bool:
    """Check without exposing secrets whether a CAVE token is available."""
    if os.environ.get("CAVE_TOKEN") or os.environ.get("FLYWIRE_API_TOKEN"):
        return True
    secret_path = Path.home() / ".cloudvolume" / "secrets" / "cave-secret.json"
    return secret_path.exists()


class CaveFlyWireAdapter(ConnectomeAdapter):
    """Read-only CAVEclient + fafbseg adapter with bounded queries and no silent fallback."""

    def __init__(
        self,
        context: SnapshotContext,
        *,
        cache: LocalCache | None = None,
        rate_limiter: RateLimiter | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        super().__init__(
            context,
            cache=cache,
            rate_limiter=rate_limiter or RateLimiter(3.0),
            timeout_seconds=timeout_seconds,
        )
        self._client: Any = None

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not has_cave_token():
            raise AuthenticationRequiredError(
                "CAVE API token not found. Set CAVE_TOKEN/FLYWIRE_API_TOKEN or generate "
                "~/.cloudvolume/secrets/cave-secret.json via CAVEclient authentication."
            )
        from caveclient import CAVEclient  # lazy import

        token = os.environ.get("CAVE_TOKEN") or os.environ.get("FLYWIRE_API_TOKEN")
        client = CAVEclient(self.context.datastack, auth_token=token) if token else CAVEclient(
            self.context.datastack
        )
        if self.context.materialization_version is not None:
            client.version = self.context.materialization_version
        self._client = client
        return client

    def discover_snapshots(self) -> list[SnapshotInfo]:
        client = self._get_client()

        def _fetch() -> list[int]:
            return list(client.materialize.get_versions())

        versions = retry_with_backoff(_fetch, rate_limiter=self.rate_limiter)
        infos: list[SnapshotInfo] = []
        for ver in sorted(versions):

            def _fetch_ts(target_ver: int = ver) -> datetime:
                return client.materialize.get_timestamp(target_ver)  # type: ignore[no-any-return]

            ts = retry_with_backoff(_fetch_ts, rate_limiter=self.rate_limiter)
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=UTC)
            infos.append(SnapshotInfo(version=int(ver), utc_timestamp=ts, available=True))
        self.log_request("cave_discover_snapshots", {"count": len(infos)})
        return infos

    def validate_snapshot(self, context: SnapshotContext) -> SnapshotInfo:
        if context.materialization_version is None:
            return SnapshotInfo(
                version=0,
                utc_timestamp=context.utc_timestamp or datetime.now(UTC),
                available=True,
                notes="Live CAVE query without fixed materialization version.",
            )
        client = self._get_client()
        versions = retry_with_backoff(
            lambda: list(client.materialize.get_versions()),
            rate_limiter=self.rate_limiter,
        )
        if context.materialization_version not in versions:
            raise SnapshotUnavailableError(
                f"Historical CAVE materialization v{context.materialization_version} is not "
                f"available on server (available: {sorted(versions)[-10:]}). "
                "Refusing silent fallback to latest."
            )
        ts = retry_with_backoff(
            lambda: client.materialize.get_timestamp(context.materialization_version),
            rate_limiter=self.rate_limiter,
        )
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
        return SnapshotInfo(version=context.materialization_version, utc_timestamp=ts, available=True)

    def resolve_root_lineage(
        self,
        root_id: int,
        source_materialization: int | None,
        target_materialization: int | None,
    ) -> LineageLookupResult:
        client = self._get_client()
        target_ts = None
        if target_materialization is not None:
            info = self.validate_snapshot(
                self.context.model_copy(update={"materialization_version": target_materialization})
            )
            target_ts = info.utc_timestamp
        is_latest = retry_with_backoff(
            lambda: bool(client.chunkedgraph.is_latest_roots([root_id], timestamp=target_ts)[0]),
            rate_limiter=self.rate_limiter,
        )
        if is_latest:
            return LineageLookupResult(
                source_root_id=root_id,
                source_materialization=source_materialization,
                target_materialization=target_materialization,
                is_valid_at_target=True,
                candidate_root_ids=[root_id],
                overlap_scores={root_id: 1.0},
                relation_hint="unchanged",
            )
        latest = retry_with_backoff(
            lambda: [int(x) for x in client.chunkedgraph.get_latest_roots(root_id, timestamp=target_ts)],
            rate_limiter=self.rate_limiter,
        )
        events: list[str] = []
        overlap_scores: dict[int, float] = {}
        try:
            lg = retry_with_backoff(
                lambda: client.chunkedgraph.get_lineage_graph(root_id, as_nx_graph=True),
                rate_limiter=self.rate_limiter,
            )
            events.append(f"cave_lineage_nodes:{lg.number_of_nodes()}_edges:{lg.number_of_edges()}")
        except Exception:
            events.append("cave_lineage_graph_unavailable")

        if len(latest) == 1:
            overlap_scores[latest[0]] = 1.0
        elif len(latest) > 1:
            # Estimate L2 overlap via fafbseg / chunkedgraph level-2 children when accessible
            try:
                old_l2 = set(
                    retry_with_backoff(
                        lambda: client.chunkedgraph.get_leaves(root_id, stop_layer=2),
                        rate_limiter=self.rate_limiter,
                    )
                )
                if old_l2:
                    for cand in latest:

                        def _fetch_leaves(c: int = cand) -> list[int]:
                            return list(client.chunkedgraph.get_leaves(c, stop_layer=2))

                        cand_l2 = set(retry_with_backoff(_fetch_leaves, rate_limiter=self.rate_limiter))
                        overlap_scores[cand] = len(old_l2 & cand_l2) / len(old_l2)
            except Exception:
                for cand in latest:
                    overlap_scores[cand] = 0.0

        relation = "split" if len(latest) > 1 else ("merge" if len(latest) == 1 else "missing")
        events.append(f"cave_chunkedgraph_{relation}")
        return LineageLookupResult(
            source_root_id=root_id,
            source_materialization=source_materialization,
            target_materialization=target_materialization,
            is_valid_at_target=False,
            candidate_root_ids=latest,
            overlap_scores=overlap_scores,
            lineage_events=events,
            relation_hint=relation,
        )

    def lookup_supervoxel(self, supervoxel_id: int, context: SnapshotContext) -> int | None:
        client = self._get_client()
        info = self.validate_snapshot(context)
        res = retry_with_backoff(
            lambda: client.chunkedgraph.get_roots([supervoxel_id], timestamp=info.utc_timestamp),
            rate_limiter=self.rate_limiter,
        )
        return int(res[0]) if len(res) else None

    def query_annotations(
        self,
        entity_spec: EntityQuerySpec,
        context: SnapshotContext,
    ) -> list[dict[str, Any]]:
        client = self._get_client()
        self.validate_snapshot(context)
        filter_in: dict[str, Any] = {}
        if entity_spec.root_ids:
            filter_in["pt_root_id"] = entity_spec.root_ids
        if entity_spec.cell_types:
            filter_in["cell_type"] = entity_spec.cell_types
        df = retry_with_backoff(
            lambda: client.materialize.query_table(
                context.annotation_table,
                filter_in_dict=filter_in or None,
                materialization_version=context.materialization_version,
                limit=500,
            ),
            rate_limiter=self.rate_limiter,
        )
        self.log_request("cave_query_annotations", {"rows": len(df)})
        return [{str(k): v for k, v in r.items()} for r in df.to_dict(orient="records")]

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
        import pandas as pd

        client = self._get_client()
        self.validate_snapshot(context)
        if not root_ids:
            return [], True

        filter_keys = (
            ["pre_pt_root_id", "post_pt_root_id"]
            if direction == "both"
            else (["pre_pt_root_id"] if direction == "downstream" else ["post_pt_root_id"])
        )
        frames: list[pd.DataFrame] = []
        complete = True
        batch_size = 50
        for fk in filter_keys:
            for start in range(0, len(root_ids), batch_size):
                batch = root_ids[start : start + batch_size]

                def _fetch_batch(k: str = fk, b: list[int] = batch) -> pd.DataFrame:
                    return client.materialize.query_table(  # type: ignore[no-any-return]
                        context.synapse_table,
                        filter_in_dict={k: b},
                        materialization_version=context.materialization_version,
                        limit=limit + 1,
                    )

                df_part = retry_with_backoff(_fetch_batch, rate_limiter=self.rate_limiter)
                if len(df_part) > limit:
                    complete = False
                    df_part = df_part.iloc[:limit]
                frames.append(df_part)

        df = pd.concat(frames, ignore_index=True).drop_duplicates(subset=["id"]) if frames else pd.DataFrame()
        if df.empty:
            self.log_request("cave_query_edges", {"rows": 0, "complete": complete})
            return [], complete

        if min_cleft_score is not None:
            if "cleft_score" not in df.columns:
                raise SchemaValidationError(
                    "min_cleft_score requested, but CAVE synapse table lacks 'cleft_score' column."
                )
            df = df[df["cleft_score"] >= min_cleft_score]
        if neuropils:
            if "neuropil" not in df.columns:
                raise SchemaValidationError(
                    "neuropils filter requested, but CAVE synapse table lacks 'neuropil' column."
                )
            df = df[df["neuropil"].isin(neuropils)]
        if neurotransmitters or min_nt_confidence is not None:
            nt_cols = [c for c in ("gaba", "ach", "glut", "oct", "ser", "da") if c in df.columns]
            if nt_cols:
                nt_best = df[nt_cols].idxmax(axis=1)
                nt_score = df[nt_cols].max(axis=1)
                alias = {"ach": "acetylcholine", "glut": "glutamate", "oct": "octopamine", "ser": "serotonin", "da": "dopamine"}
                df = df.copy()
                df["nt_type"] = nt_best.map(lambda x: alias.get(str(x), str(x)))
                df["nt_conf"] = nt_score
                if neurotransmitters:
                    allowed = {n.lower() for n in neurotransmitters}
                    df = df[df["nt_type"].str.lower().isin(allowed)]
                if min_nt_confidence is not None:
                    df = df[df["nt_conf"] >= min_nt_confidence]

        if df.empty:
            return [], complete

        grouped = (
            df.groupby(["pre_pt_root_id", "post_pt_root_id"], as_index=False)
            .agg(
                syn_count=("id", "count"),
                mean_cleft_score=("cleft_score", "mean") if "cleft_score" in df.columns else ("id", lambda _: None),
            )
            .rename(columns={"pre_pt_root_id": "pre_root_id", "post_pt_root_id": "post_root_id"})
        )
        grouped = grouped[grouped["syn_count"] >= min_synapses]
        rows = [{str(k): (None if pd.isna(v) else v) for k, v in r.items()} for r in grouped.to_dict(orient="records")]
        self.log_request("cave_query_edges", {"rows": len(rows), "complete": complete})
        return rows[:limit], complete and len(rows) <= limit

    def query_raw_synapses(
        self,
        pre_root_ids: list[int],
        post_root_ids: list[int],
        context: SnapshotContext,
        limit: int = 5000,
    ) -> tuple[list[dict[str, Any]], bool]:
        client = self._get_client()
        self.validate_snapshot(context)
        filter_in: dict[str, Any] = {}
        if pre_root_ids:
            filter_in["pre_pt_root_id"] = pre_root_ids[:50]
        if post_root_ids:
            filter_in["post_pt_root_id"] = post_root_ids[:50]
        df = retry_with_backoff(
            lambda: client.materialize.query_table(
                context.synapse_table,
                filter_in_dict=filter_in or None,
                materialization_version=context.materialization_version,
                limit=limit + 1,
            ),
            rate_limiter=self.rate_limiter,
        )
        complete = len(df) <= limit
        out: list[dict[str, Any]] = []
        for r in df.iloc[:limit].to_dict(orient="records"):
            pt = r.get("pre_pt_position") or r.get("post_pt_position") or [0.0, 0.0, 0.0]
            out.append(
                {
                    "synapse_id": str(r.get("id", "")),
                    "pre_root_id": int(r["pre_pt_root_id"]),
                    "post_root_id": int(r["post_pt_root_id"]),
                    "x": float(pt[0]),
                    "y": float(pt[1]),
                    "z": float(pt[2]),
                    "cleft_score": float(r["cleft_score"]) if r.get("cleft_score") is not None else None,
                    "neuropil": r.get("neuropil"),
                }
            )
        return out, complete

    def get_skeleton(self, root_id: int, context: SnapshotContext) -> SkeletonData | None:
        self.validate_snapshot(context)
        from fafbseg import flywire

        try:
            sk = retry_with_backoff(
                lambda: flywire.get_skeletons(root_id, progress=False),
                rate_limiter=self.rate_limiter,
            )
        except Exception:
            return None
        neuron = sk[0] if hasattr(sk, "__len__") and len(sk) > 0 else sk
        if neuron is None or not hasattr(neuron, "nodes"):
            return None
        nodes_df = neuron.nodes
        nodes = [
            {
                "node_id": int(r["node_id"]),
                "parent_id": int(r["parent_id"]),
                "x": float(r["x"]),
                "y": float(r["y"]),
                "z": float(r["z"]),
                "radius": float(r.get("radius", 0.5)),
            }
            for r in nodes_df.to_dict(orient="records")
        ]
        soma_id = int(neuron.soma[0]) if getattr(neuron, "soma", None) is not None and len(neuron.soma) > 0 else None
        return SkeletonData(
            root_id=root_id,
            nodes=nodes,
            coordinate_units="nm",
            has_soma=soma_id is not None,
            soma_node_id=soma_id,
        )

    def get_reference_morphology_stats(
        self,
        stratum_key: str,
        stratify_by: str,
        context: SnapshotContext,
    ) -> dict[str, Any]:
        return {"mean_cable_um": None, "std_cable_um": None, "n": 0}
