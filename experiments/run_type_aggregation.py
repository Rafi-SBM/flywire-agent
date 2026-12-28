"""Cell-type-aggregated connectivity (cell-type aggregation).

Demonstrates that type-aggregation recovers the distributed ``LPLC2 -> DNp01`` pathway that
per-pair ``top_k`` truncation in standard ``the tracer`` silently drops (Known Limitation #5).

For the same 210 ``LPLC2`` seed neurons at v783 it compares:
  1. Standard per-neuron ``the tracer`` (min_synapses=5, top_k=25) -> does any DNp01 survive?
  2. ``cell-type aggregation`` cell-type aggregation -> the full LPLC2 -> DNp01 type edge, independently
     verified.

Skips gracefully (recording why) when the large static connectivity table is not present.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from flywire_agent.connectivity.tracer import Tracer
from flywire_agent.connectivity.type_aggregation import (
    CellTypeConnectivityAnalyzer,
    IndependentTypeAggregationVerifier,
)
from flywire_agent.datasets.base import create_adapter
from flywire_agent.schemas.common import DatasetId, DatasetMode, SnapshotContext
from flywire_agent.schemas.plan import EntityQuerySpec, TraversalSpec, TypeAggregationSpec

DATA_DIR = Path("data/flywire_v783")
CONN_FILE = DATA_DIR / "proofread_connections_783.feather"
OUT = Path("experiments/results/type_aggregation.json")

STD_MIN_SYNAPSES = 5
STD_TOP_K = 25


def _context() -> SnapshotContext:
    return SnapshotContext(
        dataset=DatasetId.FAFB_FLYWIRE,
        mode=DatasetMode.STATIC_RELEASE,
        materialization_version=783,
    )


def main() -> dict[str, Any]:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    if not CONN_FILE.exists():
        result = {
            "phase": 33,
            "status": "SKIPPED",
            "reason": f"Static connectivity table absent: {CONN_FILE}",
        }
        OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps(result, indent=2))
        return result

    ctx = _context()
    adapter = create_adapter(ctx, static_dir=DATA_DIR)

    # Resolve LPLC2 (hemibrain_type in v783) and DNp01 (cell_type) neurons.
    lplc2 = sorted(
        {
            int(r["root_id"])
            for r in adapter.query_annotations(
                EntityQuerySpec(hemibrain_types=["LPLC2"]), ctx
            )
            if r.get("root_id") is not None
        }
    )
    dnp01 = sorted(
        {
            int(r["root_id"])
            for r in adapter.query_annotations(EntityQuerySpec(cell_types=["DNp01"]), ctx)
            if r.get("root_id") is not None
        }
    )
    dnp01_set = set(dnp01)

    # 1. Standard per-neuron the tracer downstream from all LPLC2 seeds.
    t0 = time.time()
    tracer = Tracer(adapter)
    std = tracer.trace(
        lplc2,
        TraversalSpec(
            mode="downstream",
            hops=1,
            min_synapses=STD_MIN_SYNAPSES,
            top_k=STD_TOP_K,
            max_nodes=5000,
            max_edges=20000,
        ),
        ctx,
    )
    std_secs = round(time.time() - t0, 3)
    std_dnp01_edges = [e for e in std.edges if e.post_root_id in dnp01_set]
    std_recovers_dnp01 = len(std_dnp01_edges) > 0

    # 2. cell-type aggregation type-aggregated connectivity, independently verified.
    t0 = time.time()
    spec = TypeAggregationSpec(
        direction="downstream",
        type_field="auto",
        min_type_total_synapses=1,
        restrict_partner_cell_types=["DNp01"],
    )
    analyzer = CellTypeConnectivityAnalyzer(adapter)
    agg = analyzer.analyze(["LPLC2"], spec, ctx)
    agg_secs = round(time.time() - t0, 3)
    verification = IndependentTypeAggregationVerifier().verify(
        adapter=adapter, result=agg, spec=spec, context=ctx
    )
    lplc2_dnp01 = next(
        (e for e in agg.edges if e.pre_cell_type == "LPLC2" and e.post_cell_type == "DNp01"),
        None,
    )

    result: dict[str, Any] = {
        "phase": 33,
        "status": "COMPLETED",
        "snapshot": "v783-static",
        "seed_counts": {"LPLC2": len(lplc2), "DNp01": len(dnp01)},
        "standard_circuittrace": {
            "min_synapses": STD_MIN_SYNAPSES,
            "top_k": STD_TOP_K,
            "returned_edges": len(std.edges),
            "candidate_edges": std.completeness.total_candidate_edges,
            "truncated_by_top_k": std.completeness.truncated_by_top_k,
            "recovers_lplc2_to_dnp01": std_recovers_dnp01,
            "lplc2_to_dnp01_edges_returned": len(std_dnp01_edges),
            "seconds": std_secs,
        },
        "circuittypes_aggregation": {
            "verification_status": verification.overall_status.value,
            "lplc2_to_dnp01": (lplc2_dnp01.model_dump(mode="json") if lplc2_dnp01 else None),
            "unannotated_partner_neurons": agg.unannotated_partner_neurons,
            "seconds": agg_secs,
            "verification_checks": {c.name: c.passed for c in verification.checks},
        },
        "gap_closed": bool(lplc2_dnp01 and not std_recovers_dnp01),
    }
    OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    return result


if __name__ == "__main__":
    main()
