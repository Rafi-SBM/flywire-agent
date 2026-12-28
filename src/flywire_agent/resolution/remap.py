"""Move a list of neuron IDs from one FlyWire release to another using public files only.

FlyWire annotation tables store, for every neuron, the supervoxel under its anchor point.
Supervoxels do not change between releases, root IDs do. If the same supervoxel appears in the
old and the new table, the two root IDs are the same neuron before and after proofreading.

This needs no CAVE token. It also cannot see everything CAVE can: a neuron whose anchor was
moved between the two tables comes back as ``not_found`` even if it still exists.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

UNCHANGED = "unchanged"
MOVED = "moved"
NOT_FOUND = "not_found"
AMBIGUOUS = "ambiguous"
UNKNOWN_ID = "unknown_id"


def _read_table(path: Path | str) -> pd.DataFrame:
    df = pd.read_csv(path, sep="\t", low_memory=False)
    missing = {"root_id", "supervoxel_id"} - set(df.columns)
    if missing:
        raise ValueError(f"{path} has no {sorted(missing)} column; not a FlyWire annotation table.")
    # Nullable integers on purpose. A join on plain int64 turns unmatched rows into NaN, which
    # makes the column float64 and rounds every 18-digit ID in it without a warning.
    return df.astype({"root_id": "Int64", "supervoxel_id": "Int64"})


def build_id_map(old_table: Path | str, new_table: Path | str) -> pd.DataFrame:
    """Return one row per root ID in the old table: ``old_id``, ``new_id``, ``status``.

    IDs or supervoxels that occur on more than one row of either table are marked ambiguous and
    get no new ID. The function never picks one of several candidates.
    """
    old = _read_table(old_table)[["root_id", "supervoxel_id"]].dropna()
    new = _read_table(new_table)[["root_id", "supervoxel_id"]].dropna()
    still_valid = set(new["root_id"])
    dup_old = old["root_id"].duplicated(keep=False) | old["supervoxel_id"].duplicated(keep=False)
    dup_new_sv = set(new.loc[new["supervoxel_id"].duplicated(keep=False), "supervoxel_id"])

    m = old.assign(dup=dup_old).merge(
        new.drop_duplicates("supervoxel_id").rename(columns={"root_id": "new_id"}),
        on="supervoxel_id",
        how="left",
    )
    m["dup"] = m["dup"] | m["supervoxel_id"].isin(dup_new_sv)
    m["status"] = MOVED
    m.loc[m["new_id"].isna(), "status"] = NOT_FOUND
    m.loc[(m["new_id"] == m["root_id"]).fillna(False), "status"] = UNCHANGED
    # Still a valid ID in the new release, but its anchor supervoxel was replaced in the table.
    kept = m["new_id"].isna() & m["root_id"].isin(still_valid)
    m.loc[kept, "new_id"] = m.loc[kept, "root_id"]
    m.loc[kept, "status"] = UNCHANGED
    m.loc[m["dup"], "status"] = AMBIGUOUS
    m.loc[m["dup"], "new_id"] = pd.NA
    out = m.rename(columns={"root_id": "old_id"})[["old_id", "new_id", "status"]]
    return out.drop_duplicates("old_id").reset_index(drop=True)


def remap_ids(ids: list[int], id_map: pd.DataFrame) -> pd.DataFrame:
    """Look up ``ids`` in a map from :func:`build_id_map`, keeping their order."""
    want = pd.DataFrame({"old_id": pd.array(ids, dtype="Int64")})
    out = want.merge(id_map, on="old_id", how="left")
    out["status"] = out["status"].fillna(UNKNOWN_ID)
    return out
