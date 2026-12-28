"""Fetch a manageable subset of verified FlyWire v783 skeletons via public CloudVolume GCS.

Source: https://storage.googleapis.com/flywire_v141_m783 (skeletons_mip_1, coordinates in nm).
Saves SWC files into gitignored data/flywire_v783/skeletons/ and writes a provenance manifest.
"""

from __future__ import annotations

import json
from collections import deque
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from cloudvolume import CloudVolume

GCS_V783_SOURCE = "https://storage.googleapis.com/flywire_v141_m783"


def skeleton_to_swc_text(sk: Any, root_id: int) -> str:
    """Convert a CloudVolume Skeleton (potentially multi-component) into cycle-free SWC text."""
    verts = sk.vertices
    edges = sk.edges
    radii = sk.radius if getattr(sk, "radius", None) is not None and len(sk.radius) == len(verts) else None
    n = len(verts)
    adj: list[list[int]] = [[] for _ in range(n)]
    for u, v in edges:
        ui, vi = int(u), int(v)
        if 0 <= ui < n and 0 <= vi < n and ui != vi:
            adj[ui].append(vi)
            adj[vi].append(ui)

    visited = [False] * n
    parent_of = [-1] * n
    order: list[int] = []
    for start in range(n):
        if visited[start]:
            continue
        visited[start] = True
        parent_of[start] = -1
        q = deque([start])
        while q:
            cur = q.popleft()
            order.append(cur)
            for nxt in sorted(adj[cur]):
                if not visited[nxt]:
                    visited[nxt] = True
                    parent_of[nxt] = cur
                    q.append(nxt)

    lines = [
        f"# FlyWire v783 skeleton root_id={root_id} source={GCS_V783_SOURCE} units=nm"
    ]
    for idx in order:
        x, y, z = float(verts[idx][0]), float(verts[idx][1]), float(verts[idx][2])
        rad = float(radii[idx]) if radii is not None else 50.0
        nid = idx + 1
        pid = -1 if parent_of[idx] == -1 else parent_of[idx] + 1
        lines.append(f"{nid} 0 {x:.3f} {y:.3f} {z:.3f} {rad:.3f} {pid}")
    return "\n".join(lines) + "\n"


def select_evaluation_subset(ann_path: Path) -> list[dict[str, Any]]:
    """Select 40 real v783 neurons across proofread, compact, outlier_seg, and outlier_bio."""
    df = pd.read_csv(ann_path, sep="\t", low_memory=False)
    selected: list[dict[str, Any]] = []
    seen: set[int] = set()

    def _take(sub: pd.DataFrame, group: str, limit: int) -> None:
        count = 0
        for _, row in sub.iterrows():
            if count >= limit:
                break
            rid = int(row["root_id"])
            if rid in seen:
                continue
            seen.add(rid)
            selected.append(
                {
                    "root_id": rid,
                    "group": group,
                    "cell_type": None if pd.isna(row.get("cell_type")) else str(row.get("cell_type")),
                    "hemibrain_type": None
                    if pd.isna(row.get("hemibrain_type"))
                    else str(row.get("hemibrain_type")),
                    "super_class": None
                    if pd.isna(row.get("super_class"))
                    else str(row.get("super_class")),
                    "status": None if pd.isna(row.get("status")) else str(row.get("status")),
                    "has_soma_x": not pd.isna(row.get("soma_x")),
                }
            )
            count += 1

    clean = df[df["status"].isna() & df["soma_x"].notna()]
    _take(clean[clean["cell_type"] == "DNp01"], "proofread_standard", 2)
    _take(clean[clean["hemibrain_type"] == "LC4"], "proofread_standard", 3)
    _take(clean[clean["hemibrain_type"] == "LPLC2"], "proofread_standard", 2)
    _take(clean[clean["hemibrain_type"] == "EPG"], "proofread_standard", 3)
    _take(clean[clean["hemibrain_type"] == "MBON01"], "proofread_standard", 2)

    _take(clean[clean["hemibrain_type"] == "KCab-p"], "compact_valid", 5)
    _take(clean[clean["cell_type"] == "T4a"], "compact_valid", 3)

    _take(df[df["status"] == "outlier_seg"], "biological_outlier_seg", 10)
    _take(df[df["status"] == "outlier_bio"], "biological_outlier_bio", 10)
    return selected


def main(data_dir: Path = Path("data/flywire_v783")) -> None:
    ann_path = data_dir / "Supplemental_file1_neuron_annotations.tsv"
    skel_dir = data_dir / "skeletons"
    skel_dir.mkdir(parents=True, exist_ok=True)

    subset = select_evaluation_subset(ann_path)
    cv = CloudVolume(GCS_V783_SOURCE, use_https=True, progress=False)

    fetched: list[dict[str, Any]] = []
    for item in subset:
        rid = item["root_id"]
        swc_path = skel_dir / f"{rid}.swc"
        if not swc_path.exists():
            sk = cv.skeleton.get(rid)
            swc_path.write_text(skeleton_to_swc_text(sk, rid), encoding="utf-8")
            verts = len(sk.vertices)
            cable_um = round(float(sk.cable_length()) / 1000.0, 3)
            comps = len(sk.components())
        else:
            verts = -1
            cable_um = -1.0
            comps = -1
        fetched.append({**item, "swc_file": str(swc_path), "cv_vertices": verts, "cv_cable_um": cable_um, "cv_components": comps})
        print(f"[{item['group']}] {rid} ({item['cell_type'] or item['hemibrain_type']}) -> verts={verts}, cable_um={cable_um}, comps={comps}")

    manifest = {
        "source": GCS_V783_SOURCE,
        "materialization_version": 783,
        "data_origin": "biological_flywire_v783_skeletons",
        "fetched_utc": datetime.now(UTC).isoformat(),
        "count": len(fetched),
        "neurons": fetched,
    }
    (data_dir / "skeleton_subset_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Saved {len(fetched)} real v783 skeletons to {skel_dir}")


if __name__ == "__main__":
    main()
