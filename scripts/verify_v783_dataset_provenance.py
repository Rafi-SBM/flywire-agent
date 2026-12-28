"""Verify FlyWire v783 dataset provenance, HTTP Range support, MD5/SHA-256, and snapshot alignment."""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pandas as pd
import pyarrow.feather as feather

from flywire_agent.datasets.acquire import (
    V783_CORE_ARTIFACTS,
    check_disk_space,
    compute_file_digests,
)


def check_http_range_headers() -> list[dict[str, Any]]:
    """Probe HTTP Range support on Zenodo 10676866 core connectivity endpoints (read-only 1-byte GET)."""
    probes: list[dict[str, Any]] = []
    with httpx.Client(follow_redirects=True, timeout=20.0) as client:
        for spec in V783_CORE_ARTIFACTS:
            if "zenodo.org" not in spec.url:
                continue
            resp = client.get(spec.url, headers={"Range": "bytes=0-0"})
            probes.append(
                {
                    "filename": spec.filename,
                    "url": spec.url,
                    "status_code": resp.status_code,
                    "accept_ranges": resp.headers.get("accept-ranges"),
                    "content_range": resp.headers.get("content-range"),
                    "supports_range_206": resp.status_code == 206,
                }
            )
    return probes


def verify_v783_provenance(
    data_dir: Path = Path("data/flywire_v783"),
    out_path: Path = Path("data/flywire_v783/verified_provenance_audit.json"),
) -> dict[str, Any]:
    check_disk_space(data_dir, required_bytes=0)
    du = shutil.disk_usage(data_dir)
    disk = {
        "total_gb": round(du.total / 1e9, 2),
        "used_gb": round(du.used / 1e9, 2),
        "free_gb": round(du.free / 1e9, 2),
    }
    range_probes = check_http_range_headers()

    artifact_audits: dict[str, Any] = {}
    for spec in V783_CORE_ARTIFACTS:
        p = data_dir / spec.filename
        if not p.exists():
            artifact_audits[spec.filename] = {
                "present": False,
                "expected_bytes": spec.expected_bytes,
                "expected_md5": spec.expected_md5,
                "part_exists": (data_dir / f"{spec.filename}.part").exists(),
                "part_bytes": (data_dir / f"{spec.filename}.part").stat().st_size
                if (data_dir / f"{spec.filename}.part").exists()
                else 0,
            }
            continue
        file_bytes = p.stat().st_size
        digests = compute_file_digests(p)
        size_ok = spec.expected_bytes is None or file_bytes == spec.expected_bytes
        md5_ok = spec.expected_md5 is None or digests["md5"] == spec.expected_md5
        if not size_ok or not md5_ok:
            raise ValueError(
                f"Checksum/size mismatch on {spec.filename}: size_ok={size_ok}, md5_ok={md5_ok}"
            )
        artifact_audits[spec.filename] = {
            "present": True,
            "bytes": file_bytes,
            **digests,
            "expected_bytes": spec.expected_bytes,
            "expected_md5": spec.expected_md5,
            "size_verified": size_ok,
            "md5_verified": md5_ok,
            "license": spec.license_id,
            "source": spec.source_name,
        }

    # Snapshot compatibility across annotations, proofread_root_ids, and proofread_connections
    ann = pd.read_csv(
        data_dir / "Supplemental_file1_neuron_annotations.tsv",
        sep="\t",
        usecols=["root_id", "supervoxel_id", "cell_type", "super_class", "status"],
        low_memory=False,
    )
    ann_roots = {int(x) for x in ann["root_id"].dropna()}
    pr_roots = {int(x) for x in np.load(data_dir / "proofread_root_ids_783.npy")}

    compat: dict[str, Any] = {
        "annotations_neuron_count": len(ann_roots),
        "proofread_root_ids_count": len(pr_roots),
        "ann_vs_proofread_exact_overlap": len(ann_roots & pr_roots),
        "ann_vs_proofread_symmetric_diff": len(ann_roots ^ pr_roots),
    }

    conn_path = data_dir / "proofread_connections_783.feather"
    if conn_path.exists():
        tbl = feather.read_table(conn_path, memory_map=True)
        pre_set = {int(x) for x in tbl.column("pre_pt_root_id").to_numpy()}
        post_set = {int(x) for x in tbl.column("post_pt_root_id").to_numpy()}
        conn_roots = pre_set | post_set
        compat["connectivity_rows"] = tbl.num_rows
        compat["connectivity_schema"] = {f.name: str(f.type) for f in tbl.schema}
        compat["connectivity_unique_roots"] = len(conn_roots)
        compat["connectivity_roots_in_v210_annotations"] = len(conn_roots & ann_roots)
        compat["connectivity_roots_missing_from_annotations"] = len(conn_roots - ann_roots)
        compat["connectivity_roots_missing_from_proofread_npy"] = len(conn_roots - pr_roots)

    report = {
        "experiment": "Verified Dataset Provenance Audit",
        "audited_utc": datetime.now(UTC).isoformat(),
        "materialization_version": 783,
        "annotations_tag": "flyconnectome/flywire_annotations@v2.1.0 (ebd66db2596f)",
        "connectivity_zenodo_record": "10676866",
        "disk_space": disk,
        "http_range_probes": range_probes,
        "artifacts": artifact_audits,
        "snapshot_compatibility": compat,
    }
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    res = verify_v783_provenance()
    print(json.dumps(res, indent=2))
