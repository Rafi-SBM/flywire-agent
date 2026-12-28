"""What happens when v630 neuron IDs are used against the v783 connectome?

A saved list of FlyWire root IDs is only valid for the release it came from. This script
measures what a plain ID join does when the list is one release old, using public files only
(no CAVE token):

  annotations v1.1.0   root IDs at materialization 630   (flyconnectome/flywire_annotations)
  annotations v2.1.0   root IDs at materialization 783   (flyconnectome/flywire_annotations)
  connectivity 630/783 neuron-to-neuron synapse counts   (philshiu/Drosophila_brain_model)

The 783 connectivity file is checked pair by pair against the Zenodo 10676866 release before
anything else runs.

Three totals are computed for every pair of cell types, with the same v630 labels each time:

  s630    v630 IDs on v630 edges           what the original analysis saw
  stale   v630 IDs on v783 edges           what a re-run with old IDs sees
  mapped  v630 IDs moved to v783 by supervoxel, on v783 edges

``stale`` against ``mapped`` is the error caused by the join. ``mapped`` against ``s630`` is
the change caused by proofreading. They are different things and only the first is a bug.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd
import pyarrow.feather as feather

from flywire_agent.resolution.remap import build_id_map

DATA = Path("data")
ANN_630 = DATA / "flywire_v630/annotations_v1.1.0.tsv"
ANN_783 = DATA / "flywire_v783/Supplemental_file1_neuron_annotations.tsv"
CONN_630 = DATA / "shiu_2024/connectivity_630.parquet"
CONN_783 = DATA / "shiu_2024/connectivity_783.parquet"
ZENODO_783 = DATA / "flywire_v783/proofread_connections_783.feather"
OUT = Path("experiments/results/version_drift_630_783.json")

EXAMPLES = [("LPLC2", "DNp01"), ("LC4", "DNp01"), ("EPG", "PEN_a(PEN1)"), ("ORN_DA1", "DA1_lPN")]


def _label(df: pd.DataFrame) -> pd.Series:
    """cell_type if present, otherwise hemibrain_type."""
    return df["cell_type"].fillna(df["hemibrain_type"])


def load_mapping() -> tuple[pd.DataFrame, dict[str, Any]]:
    """v630 neurons with their v783 ID, and checks that the mapping is right."""
    id_map = build_id_map(ANN_630, ANN_783)
    old = pd.read_csv(ANN_630, sep="\t", low_memory=False)
    new = pd.read_csv(ANN_783, sep="\t", low_memory=False)
    old["label"] = _label(old)
    # The annotation table has its own "status" column, so the mapping's is renamed.
    usable = id_map[id_map["status"] != "ambiguous"].rename(columns={"status": "fate"})
    m = old.astype({"root_id": "Int64"}).merge(usable, left_on="root_id", right_on="old_id")
    nuclei = new[["root_id", "nucleus_id"]].astype({"root_id": "Int64"})
    m = m.merge(
        nuclei.rename(columns={"root_id": "new_id", "nucleus_id": "nucleus_783"}),
        on="new_id",
        how="left",
    )
    m["root_783"] = m["new_id"]
    m["still_valid"] = m["root_id"].isin(set(new["root_id"]))

    # A valid ID must map to itself. This once caught 64-bit IDs being rounded in a join.
    wrong = int((m["still_valid"] & (m["root_783"] != m["root_id"]).fillna(True)).sum())
    if wrong:
        raise SystemExit(f"{wrong} still-valid IDs map to something else; the mapping is broken.")

    moved = m["fate"] == "moved"
    nuc = m["nucleus_id"].notna() & m["nucleus_783"].notna() & moved
    status = m["fate"].value_counts()
    by_class = m.groupby("super_class")["still_valid"].agg(["size", "mean"])
    fate = {
        "rows_in_v630_table": len(old),
        "rows_left_out_as_ambiguous": len(old) - len(m),
        "neurons": len(m),
        "id_unchanged": int(status["unchanged"]),
        "id_stale": int((~m["still_valid"]).sum()),
        "stale_and_recovered": int(status["moved"]),
        "stale_and_not_recovered": int(status["not_found"]),
        "checks": {
            "valid_ids_mapped_elsewhere": wrong,
            "moved_neurons_sharing_a_v783_id": int(m.loc[moved, "root_783"].duplicated().sum()),
            "moved_neurons_with_a_nucleus_in_both": int(nuc.sum()),
            "moved_neurons_whose_nucleus_matches": int(
                (m["nucleus_id"] == m["nucleus_783"])[nuc].sum()
            ),
        },
        "stale_fraction_by_super_class": {
            str(k): {"neurons": int(r["size"]), "stale": round(1 - float(r["mean"]), 4)}
            for k, r in by_class.sort_values("size", ascending=False).iterrows()
        },
    }
    return m, fate


def check_sources(con: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    con.register("zen", feather.read_table(ZENODO_783, memory_map=True))
    row = con.execute(
        f"""WITH z AS (SELECT pre_pt_root_id a, post_pt_root_id b, SUM(syn_count) s FROM zen GROUP BY 1,2),
        s AS (SELECT Presynaptic_ID a, Postsynaptic_ID b, SUM(Connectivity) s FROM '{CONN_783}' GROUP BY 1,2)
        SELECT COUNT(*), SUM((z.s = s.s)::INT) FROM z FULL JOIN s USING (a, b)"""
    ).fetchall()[0]
    if row[0] != row[1]:
        raise SystemExit(f"v783 sources disagree on {row[0] - row[1]} pairs; not comparable.")
    return {"pairs": int(row[0]), "pairs_with_equal_counts": int(row[1])}


def type_pair_totals(con: duckdb.DuckDBPyConnection, m: pd.DataFrame) -> pd.DataFrame:
    """Synapse totals per (pre type, post type) under the three ID treatments."""
    typed = m[m["label"].notna()]
    old_ids = typed[["root_id", "label"]].rename(columns={"root_id": "id"}).astype({"id": "int64"})
    con.register("old_ids", old_ids)
    ok = typed[typed["root_783"].notna()]
    new_ids = ok[["root_783", "label"]].rename(columns={"root_783": "id"})
    # Two v630 neurons that became one v783 neuron must not count its synapses twice.
    new_ids = new_ids.drop_duplicates("id").astype({"id": "int64"})
    con.register("new_ids", new_ids)

    def q(path: Path, ids: str, name: str) -> pd.DataFrame:
        return con.execute(
            f"""SELECT p.label pre, q.label post, SUM(e.Connectivity)::BIGINT {name}
            FROM '{path}' e JOIN {ids} p ON e.Presynaptic_ID = p.id
            JOIN {ids} q ON e.Postsynaptic_ID = q.id GROUP BY 1, 2"""
        ).df()

    out = q(CONN_630, "old_ids", "s630")
    out = out.merge(q(CONN_783, "old_ids", "stale"), on=["pre", "post"], how="outer")
    out = out.merge(q(CONN_783, "new_ids", "mapped"), on=["pre", "post"], how="outer")
    return out.fillna({"s630": 0, "stale": 0, "mapped": 0})


def summarise_pairs(t: pd.DataFrame, min_syn: int) -> dict[str, Any]:
    """Change since v630 that a re-run on v783 would report, with old and with mapped IDs."""
    d = t[(t["mapped"] >= min_syn) & (t["s630"] >= min_syn)]
    out: dict[str, Any] = {"min_synapses": min_syn, "type_pairs": len(d)}
    for col in ("stale", "mapped"):
        ratio = d[col] / d["s630"]
        out[col] = {
            "median_share_of_v630_count": round(float(ratio.median()), 4),
            "changed_over_10pct": round(float((abs(ratio - 1) > 0.1).mean()), 4),
            "changed_over_50pct": round(float((abs(ratio - 1) > 0.5).mean()), 4),
            "gone": round(float((ratio == 0).mean()), 4),
        }
    return out


def histogram(t: pd.DataFrame, min_syn: int = 100) -> dict[str, Any]:
    """Synapses counted on v783 as a share of the v630 count, in 10-point bins."""
    d = t[(t["s630"] >= min_syn) & (t["mapped"] >= min_syn)]
    edges = [-1.0, *np.arange(0.05, 1.06, 0.1).round(2), np.inf]
    names = [*(str(k) for k in range(0, 101, 10)), "110+"]
    counts = {c: np.histogram(d[c] / d["s630"], bins=edges)[0].tolist() for c in ("stale", "mapped")}
    return {"min_synapses": min_syn, "type_pairs": len(d), "bin_centre_percent": names, **counts}


def top_partner_change(t: pd.DataFrame, col: str, ref: str, min_total: int = 100) -> dict[str, Any]:
    """How often the strongest downstream partner type differs between two treatments."""
    same1 = n = gone = 0
    overlap = []
    for _, g in t.groupby("pre"):
        if g[ref].sum() < min_total:
            continue
        n += 1
        a = g[g[ref] > 0].sort_values([ref, "post"], ascending=[False, True])["post"].head(10)
        b = g[g[col] > 0].sort_values([col, "post"], ascending=[False, True])["post"].head(10)
        if b.empty:
            gone += 1
            overlap.append(0.0)
            continue
        same1 += int(a.iloc[0] == b.iloc[0])
        overlap.append(len(set(a) & set(b)) / len(a))
    return {
        "types": n,
        "strongest_partner_changed": round(1 - same1 / n, 4),
        "no_output_at_all": gone,
        "mean_top10_overlap": round(float(np.mean(overlap)), 4),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--pairs-csv", type=Path, default=None, help="Also write the per-pair table.")
    args = ap.parse_args()
    missing = [str(p) for p in (ANN_630, ANN_783, CONN_630, CONN_783, ZENODO_783) if not p.exists()]
    if missing:
        raise SystemExit("Missing input files (see docs/VERSION_DRIFT.md): " + ", ".join(missing))

    con = duckdb.connect()
    source_check = check_sources(con)
    m, fate = load_mapping()

    typed = m[m["label"].notna()]
    per_type = typed.groupby("label")["still_valid"].agg(["size", "sum"])
    multi = per_type[per_type["size"] >= 2]
    partial = (multi["sum"] > 0) & (multi["sum"] < multi["size"])
    type_join = {
        "types_with_2_or_more_neurons": len(multi),
        "all_ids_valid": int((multi["sum"] == multi["size"]).sum()),
        "some_ids_missing_result_still_returned": int(partial.sum()),
        "all_ids_missing_empty_result": int((multi["sum"] == 0).sum()),
    }

    t = type_pair_totals(con, m)
    if args.pairs_csv:
        t.to_csv(args.pairs_csv, index=False)
    n_over = int((t["stale"] > t["mapped"]).sum())

    examples = []
    for pre, post in EXAMPLES:
        r = t[(t["pre"] == pre) & (t["post"] == post)]
        s = per_type.reindex([pre, post])
        if r.empty or s.isna().any().any():
            continue
        examples.append(
            {
                "pre": pre,
                "post": post,
                "pre_ids_valid": f"{int(s.loc[pre, 'sum'])}/{int(s.loc[pre, 'size'])}",
                "post_ids_valid": f"{int(s.loc[post, 'sum'])}/{int(s.loc[post, 'size'])}",
                "s630": int(r["s630"].iloc[0]),
                "stale": int(r["stale"].iloc[0]),
                "mapped": int(r["mapped"].iloc[0]),
            }
        )

    result = {
        "experiment": "FlyWire v630 to v783 identifier drift",
        "source_check_783": source_check,
        "id_fate": fate,
        "cell_type_joins": type_join,
        "typed_neurons": len(typed),
        "type_pairs_where_stale_exceeds_mapped": n_over,
        "type_pair_totals": [summarise_pairs(t, k) for k in (50, 100, 500)],
        "share_of_v630_count": histogram(t),
        "top_partners": {
            "stale": top_partner_change(t, "stale", "s630"),
            "mapped": top_partner_change(t, "mapped", "s630"),
        },
        "examples": examples,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
