"""How much of LPLC2 to DNp01 is visible under different ways of keeping the top partners.

``Tracer`` keeps its ``top_k`` pairs over the whole query. This compares that with keeping the
top partners of each neuron, and with summing by cell type before ranking.
"""

from __future__ import annotations

import json
from pathlib import Path

from flywire_agent.connectivity.tracer import Tracer
from flywire_agent.connectivity.type_aggregation import (
    CellTypeConnectivityAnalyzer,
    IndependentTypeAggregationVerifier,
)
from flywire_agent.datasets.base import create_adapter
from flywire_agent.schemas.common import DatasetId, DatasetMode, SnapshotContext
from flywire_agent.schemas.plan import EntityQuerySpec, TraversalSpec, TypeAggregationSpec

DATA_DIR = Path("data/flywire_v783")
OUT = Path("experiments/results/type_aggregation.json")
MIN_SYNAPSES, TOP_K = 5, 25


def main() -> None:
    if not (DATA_DIR / "proofread_connections_783.feather").exists():
        raise SystemExit("Needs the v783 files, see docs/DATASET_ACCESS.md")
    ctx = SnapshotContext(
        dataset=DatasetId.FAFB_FLYWIRE, mode=DatasetMode.STATIC_RELEASE, materialization_version=783
    )
    adapter = create_adapter(ctx, static_dir=DATA_DIR)

    def ids(spec: EntityQuerySpec) -> list[int]:
        return sorted(int(r["root_id"]) for r in adapter.query_annotations(spec, ctx))

    lplc2 = ids(EntityQuerySpec(hemibrain_types=["LPLC2"]))
    dnp01 = set(ids(EntityQuerySpec(cell_types=["DNp01"])))
    spec = TraversalSpec(
        mode="downstream", min_synapses=MIN_SYNAPSES, top_k=TOP_K, max_nodes=5000, max_edges=20000
    )
    tracer = Tracer(adapter)

    def kept(edges: list) -> dict[str, int]:  # type: ignore[type-arg]
        hits = [e.synapse_count for e in edges if e.post_root_id in dnp01]
        return {"pairs": len(hits), "synapses": sum(hits)}

    whole = tracer.trace(lplc2, spec, ctx)
    single = [e for n in lplc2 for e in tracer.trace([n], spec, ctx).edges]
    agg_spec = TypeAggregationSpec(restrict_partner_cell_types=["DNp01"], min_type_total_synapses=1)
    agg = CellTypeConnectivityAnalyzer(adapter).analyze(["LPLC2"], agg_spec, ctx)
    check = IndependentTypeAggregationVerifier().verify(
        adapter=adapter, result=agg, spec=agg_spec, context=ctx
    )
    result = {
        "seed_neurons": len(lplc2),
        "min_synapses": MIN_SYNAPSES,
        "top_k": TOP_K,
        "lplc2_to_dnp01": {
            "top_k_over_the_whole_query": kept(whole.edges),
            "top_k_for_each_neuron": kept(single),
            "summed_by_cell_type": {
                "pairs": agg.edges[0].connected_pair_count,
                "synapses": agg.edges[0].total_synapses,
            },
        },
        "recount": check.overall_status.value,
    }
    OUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
