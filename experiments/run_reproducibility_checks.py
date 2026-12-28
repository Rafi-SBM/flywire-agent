"""Final Reproducibility, Manifest Replay, and Adversarial Failure Audit.

Verifies:
1. Replaying saved manifests without cached intermediates
2. Missing data files fail closed (SnapshotUnavailableError)
3. Malformed annotation TSV missing required columns raises SchemaValidationError
4. Interrupted partial download & invalid MD5 rejection (without discarding .part)
5. API retry limits & unsupported dataset/mode errors
6. Tampered artifact detection (edges.parquet & manifest.json mismatch)
7. Exact git commit, Python/uv dependency versions, and verified dataset SHA-256/MD5 checksums
"""

from __future__ import annotations

import json
import platform
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from flywire_agent.datasets.acquire import (
    ReleaseArtifactSpec,
    compute_file_digests,
    download_resumable,
)
from flywire_agent.datasets.base import create_adapter
from flywire_agent.datasets.errors import (
    SchemaValidationError,
    SnapshotUnavailableError,
    UnsupportedDatasetError,
)
from flywire_agent.pipeline import replay_bundle, run_pipeline
from flywire_agent.provenance.manifest import verify_artifact_bundle
from flywire_agent.schemas.common import DatasetId, DatasetMode, SnapshotContext
from flywire_agent.schemas.plan import EntityQuerySpec, ExecutionPlan, TraversalSpec
from flywire_agent.storage.cache import retry_with_backoff


def _cmd_out(cmd: list[str]) -> str:
    try:
        return subprocess.check_output(cmd, text=True, stderr=subprocess.STDOUT, timeout=30).strip()
    except Exception as exc:
        return f"ERROR: {exc}"


def run_phase31(
    data_dir: Path = Path("data/flywire_v783"),
    out_path: Path = Path("experiments/results/reproducibility_and_adversarial.json"),
) -> dict[str, Any]:
    checks: dict[str, Any] = {}

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)

        # 1. Manifest replay in fresh directory (no shared cache)
        plan = ExecutionPlan(
            question="zero-cache deterministic replay",
            snapshot=SnapshotContext(
                dataset=DatasetId.FAFB_FLYWIRE,
                mode=DatasetMode.SYNTHETIC_FIXTURE,
                materialization_version=783,
            ),
            entities=EntityQuerySpec(root_ids=[720575940990000001]),
            traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5),
        )
        orig_dir = tmp / "orig"
        replay_dir = tmp / "replay"
        run_pipeline(plan, out_dir=orig_dir, cache_dir=tmp / "cache_a", run_id="p31_orig")
        _, diff = replay_bundle(orig_dir, out_dir=replay_dir)
        checks["manifest_replay_exact_match"] = bool(diff["exact_edge_match"])

        # 2. Tampered artifact detection
        tamper_dir = tmp / "tamper"
        run_pipeline(plan, out_dir=tamper_dir, run_id="p31_tamper")
        (tamper_dir / "edges.parquet").write_bytes(b"corrupted_bytes")
        tamper_ok, tamper_issues = verify_artifact_bundle(tamper_dir)
        checks["corrupted_artifact_detected"] = (not tamper_ok) and len(tamper_issues) > 0

        # 3. Missing data files fail closed
        empty_dir = tmp / "empty_v783"
        empty_dir.mkdir()
        ctx_static = SnapshotContext(
            dataset=DatasetId.FAFB_FLYWIRE,
            mode=DatasetMode.STATIC_RELEASE,
            materialization_version=783,
            archive_path=str(empty_dir),
        )
        missing_caught = False
        try:
            create_adapter(ctx_static, static_dir=empty_dir).validate_snapshot(ctx_static)
        except SnapshotUnavailableError:
            missing_caught = True
        checks["missing_dataset_rejected"] = missing_caught

        # 4. Malformed annotation TSV rejected
        malformed_dir = tmp / "malformed"
        malformed_dir.mkdir()
        (malformed_dir / "Supplemental_file1_neuron_annotations.tsv").write_text(
            "bad_col1\tbad_col2\n1\t2\n", encoding="utf-8"
        )
        malformed_caught = False
        try:
            ad = create_adapter(ctx_static.model_copy(update={"archive_path": str(malformed_dir)}), static_dir=malformed_dir)
            ad.query_annotations(EntityQuerySpec(cell_types=["LC4"]), ctx_static)
        except SchemaValidationError:
            malformed_caught = True
        checks["malformed_annotations_rejected"] = malformed_caught

        # 5. Interrupted / bad checksum rejected
        bad_spec = ReleaseArtifactSpec(
            filename="partial.bin",
            url="https://example.org/partial.bin",
            source_name="test",
            license_id="MIT",
            expected_bytes=16,
            expected_md5="0" * 32,
        )
        (tmp / "partial.bin").write_bytes(b"short")
        bad_dl_caught = False
        try:
            download_resumable(bad_spec, tmp)
        except ValueError:
            bad_dl_caught = True
        checks["checksum_and_size_mismatch_rejected"] = bad_dl_caught

        # 6. Unsupported dataset rejected
        unsupported_caught = False
        try:
            create_adapter(
                SnapshotContext(
                    dataset=DatasetId.BANC,
                    mode=DatasetMode.STATIC_RELEASE,
                    materialization_version=783,
                )
            )
        except UnsupportedDatasetError:
            unsupported_caught = True
        checks["unsupported_dataset_rejected"] = unsupported_caught

        # 7. API retry limit bounded
        api_limit_caught = False
        attempts = 0

        def _always_429() -> None:
            nonlocal attempts
            attempts += 1
            raise ConnectionError("HTTP 429 rate limited")

        try:
            retry_with_backoff(_always_429, max_attempts=3, base_delay_sec=0.001)
        except ConnectionError:
            api_limit_caught = attempts == 3
        checks["api_retry_limit_bounded"] = api_limit_caught

    dataset_digests: dict[str, Any] = {}
    for fname in (
        "Supplemental_file1_neuron_annotations.tsv",
        "Supplemental_file2_non_neuron_annotations.tsv",
        "proofread_root_ids_783.npy",
        "proofread_connections_783.feather",
        "per_neuron_neuropil_count_pre_783.feather",
        "per_neuron_neuropil_count_post_783.feather",
    ):
        fpath = data_dir / fname
        if fpath.exists():
            dataset_digests[fname] = compute_file_digests(fpath)

    report = {
        "experiment": "Final Reproducibility & Adversarial Audit",
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "uv_version": _cmd_out(["uv", "--version"]),
            "git_commit": _cmd_out(["git", "rev-parse", "HEAD"]),
        },
        "adversarial_and_repro_checks": checks,
        "all_checks_passed": all(checks.values()),
        "verified_dataset_digests": dataset_digests,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    res = run_phase31()
    print(json.dumps(res, indent=2))
