"""Verified, resumable public dataset acquisition and provenance manifest for FlyWire v783."""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

FLYWIRE_ANNOTATIONS_TAG = "v2.1.0"
FLYWIRE_ANNOTATIONS_COMMIT = "ebd66db2596f"


@dataclass(frozen=True)
class ReleaseArtifactSpec:
    filename: str
    url: str
    source_name: str
    license_id: str
    expected_bytes: int | None
    expected_md5: str | None
    requires_explicit_large_confirm: bool = False
    description: str = ""


V783_CORE_ARTIFACTS: tuple[ReleaseArtifactSpec, ...] = (
    ReleaseArtifactSpec(
        filename="Supplemental_file1_neuron_annotations.tsv",
        url=(
            f"https://raw.githubusercontent.com/flyconnectome/flywire_annotations/"
            f"{FLYWIRE_ANNOTATIONS_COMMIT}/supplemental_files/Supplemental_file1_neuron_annotations.tsv"
        ),
        source_name=f"flyconnectome/flywire_annotations@{FLYWIRE_ANNOTATIONS_TAG} ({FLYWIRE_ANNOTATIONS_COMMIT})",
        license_id="CC-BY-4.0 / flywire_annotations",
        expected_bytes=None,
        expected_md5=None,
        requires_explicit_large_confirm=False,
        description="Pinned v2.1.0 neuron annotations (Schlegel et al., Nature 2024).",
    ),
    ReleaseArtifactSpec(
        filename="Supplemental_file2_non_neuron_annotations.tsv",
        url=(
            f"https://raw.githubusercontent.com/flyconnectome/flywire_annotations/"
            f"{FLYWIRE_ANNOTATIONS_COMMIT}/supplemental_files/Supplemental_file2_non_neuron_annotations.tsv"
        ),
        source_name=f"flyconnectome/flywire_annotations@{FLYWIRE_ANNOTATIONS_TAG} ({FLYWIRE_ANNOTATIONS_COMMIT})",
        license_id="CC-BY-4.0 / flywire_annotations",
        expected_bytes=None,
        expected_md5=None,
        requires_explicit_large_confirm=False,
        description="Pinned v2.1.0 non-neuronal annotations (glia/trachea).",
    ),
    ReleaseArtifactSpec(
        filename="proofread_root_ids_783.npy",
        url="https://zenodo.org/records/10676866/files/proofread_root_ids_783.npy?download=1",
        source_name="Zenodo record 10676866",
        license_id="CC-BY-4.0",
        expected_bytes=1114168,
        expected_md5="e0e6c19732fd8c7a4e39a2d170105421",
        requires_explicit_large_confirm=False,
        description="Array of 139,255 proofread FlyWire v783 root IDs.",
    ),
    ReleaseArtifactSpec(
        filename="proofread_connections_783.feather",
        url="https://zenodo.org/records/10676866/files/proofread_connections_783.feather?download=1",
        source_name="Zenodo record 10676866",
        license_id="CC-BY-4.0",
        expected_bytes=852022274,
        expected_md5="f48f972d262323a102aed49af1396b8a",
        requires_explicit_large_confirm=False,
        description="Whole-brain FlyWire v783 proofread edge table (~852 MB).",
    ),
    ReleaseArtifactSpec(
        filename="per_neuron_neuropil_count_pre_783.feather",
        url="https://zenodo.org/records/10676866/files/per_neuron_neuropil_count_pre_783.feather?download=1",
        source_name="Zenodo record 10676866",
        license_id="CC-BY-4.0",
        expected_bytes=16853770,
        expected_md5="90fcdb42c1ba05ed92820840fa1e6ba0",
        requires_explicit_large_confirm=False,
        description="Per-neuron presynaptic counts by neuropil (~16.8 MB).",
    ),
    ReleaseArtifactSpec(
        filename="per_neuron_neuropil_count_post_783.feather",
        url="https://zenodo.org/records/10676866/files/per_neuron_neuropil_count_post_783.feather?download=1",
        source_name="Zenodo record 10676866",
        license_id="CC-BY-4.0",
        expected_bytes=233843050,
        expected_md5="bb5999f10920ade803d9f37097a43a56",
        requires_explicit_large_confirm=False,
        description="Per-neuron postsynaptic counts by neuropil (~233.8 MB).",
    ),
)

V783_LARGE_OPTIONAL_ARTIFACTS: tuple[ReleaseArtifactSpec, ...] = (
    ReleaseArtifactSpec(
        filename="sk_lod1_783_healed_ds2.parquet",
        url="https://zenodo.org/api/records/10877326/files/sk_lod1_783_healed_ds2.parquet/content",
        source_name="Zenodo record 10877326",
        license_id="CC-BY-4.0",
        expected_bytes=5355543468,
        expected_md5="a4c104776f33ec539ef859064c4de3df",
        requires_explicit_large_confirm=True,
        description="Full v783 healed skeletons Parquet (~5.36 GB).",
    ),
    ReleaseArtifactSpec(
        filename="flywire_synapses_783.feather",
        url="https://zenodo.org/api/records/10676866/files/flywire_synapses_783.feather/content",
        source_name="Zenodo record 10676866",
        license_id="CC-BY-4.0",
        expected_bytes=9492998242,
        expected_md5="f8f1b97c9d4b0ea9b4c8b287f6b99091",
        requires_explicit_large_confirm=True,
        description="Full v783 individual synapses table (~9.49 GB).",
    ),
)


def compute_file_digests(path: Path) -> dict[str, str]:
    """Compute MD5 and SHA-256 checksums in streaming 1 MiB chunks."""
    md5 = hashlib.md5()
    sha256 = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1048576), b""):
            md5.update(chunk)
            sha256.update(chunk)
    return {"md5": md5.hexdigest(), "sha256": sha256.hexdigest()}


def check_disk_space(dest_dir: Path, required_bytes: int, safety_buffer_bytes: int = 2_000_000_000) -> None:
    """Verify sufficient free disk space before writing large connectome artifacts."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    usage = shutil.disk_usage(dest_dir)
    if usage.free < required_bytes + safety_buffer_bytes:
        raise OSError(
            f"Insufficient disk space in {dest_dir}: free={usage.free / 1e9:.2f} GB, "
            f"required={required_bytes / 1e9:.2f} GB + {safety_buffer_bytes / 1e9:.2f} GB buffer."
        )


def download_resumable(
    spec: ReleaseArtifactSpec,
    dest_dir: Path,
    *,
    allow_large: bool = False,
    timeout_seconds: float = 300.0,
) -> dict[str, Any]:
    """Download an artifact with HTTP Range resume, size check, and MD5/SHA-256 verification."""
    if spec.requires_explicit_large_confirm and not allow_large:
        raise PermissionError(
            f"Artifact '{spec.filename}' ({(spec.expected_bytes or 0) / 1e9:.2f} GB) requires "
            "explicit large-download confirmation (allow_large=True)."
        )

    dest_dir.mkdir(parents=True, exist_ok=True)
    final_path = dest_dir / spec.filename
    part_path = dest_dir / f"{spec.filename}.part"

    if final_path.exists():
        size = final_path.stat().st_size
        digests = compute_file_digests(final_path)
        size_ok = spec.expected_bytes is None or size == spec.expected_bytes
        md5_ok = spec.expected_md5 is None or digests["md5"] == spec.expected_md5
        if size_ok and md5_ok:
            return {
                **asdict(spec),
                "path": str(final_path),
                "actual_bytes": size,
                "md5": digests["md5"],
                "sha256": digests["sha256"],
                "verified": True,
                "status": "already_present_verified",
            }
        raise ValueError(
            f"Existing file {final_path} failed integrity verification: "
            f"size={size} (expected {spec.expected_bytes}), md5={digests['md5']} (expected {spec.expected_md5})."
        )

    if spec.expected_bytes is not None:
        existing_part = part_path.stat().st_size if part_path.exists() else 0
        remaining = max(0, spec.expected_bytes - existing_part)
        check_disk_space(dest_dir, remaining)

    for attempt in range(1, 31):
        resume_offset = part_path.stat().st_size if part_path.exists() else 0
        if spec.expected_bytes is not None and resume_offset >= spec.expected_bytes:
            break
        headers: dict[str, str] = {}
        if resume_offset > 0:
            headers["Range"] = f"bytes={resume_offset}-"
        try:
            with httpx.stream(
                "GET", spec.url, headers=headers, follow_redirects=True, timeout=timeout_seconds
            ) as resp:
                if resp.status_code == 416:
                    resume_offset = 0
                else:
                    resp.raise_for_status()
                mode = "ab" if (resume_offset > 0 and resp.status_code == 206) else "wb"
                with part_path.open(mode) as handle:
                    for chunk in resp.iter_bytes(chunk_size=1048576):
                        handle.write(chunk)
            break
        except (httpx.TransportError, httpx.StreamError):
            if attempt == 30:
                raise
            import time

            time.sleep(min(10.0, 1.0 * attempt))

    actual_bytes = part_path.stat().st_size
    if spec.expected_bytes is not None and actual_bytes != spec.expected_bytes:
        raise ValueError(
            f"Download size mismatch for {spec.filename}: got {actual_bytes}, expected {spec.expected_bytes}."
        )
    digests = compute_file_digests(part_path)
    if spec.expected_md5 is not None and digests["md5"] != spec.expected_md5:
        raise ValueError(
            f"MD5 checksum mismatch for {spec.filename}: got {digests['md5']}, expected {spec.expected_md5}."
        )

    part_path.replace(final_path)
    return {
        **asdict(spec),
        "path": str(final_path),
        "actual_bytes": actual_bytes,
        "md5": digests["md5"],
        "sha256": digests["sha256"],
        "verified": True,
        "status": "downloaded_verified",
    }


def acquire_v783_core(
    dest_dir: Path | str = Path("data/flywire_v783"),
    *,
    include_connectivity: bool = True,
) -> dict[str, Any]:
    """Acquire pinned v783 FlyWire annotations and Zenodo 10676866 connectivity artifacts."""
    target = Path(dest_dir)
    specs = (
        list(V783_CORE_ARTIFACTS)
        if include_connectivity
        else [s for s in V783_CORE_ARTIFACTS if not s.filename.endswith(".feather")]
    )
    total_expected = sum(s.expected_bytes or 50_000_000 for s in specs)
    check_disk_space(target, total_expected)

    records = [download_resumable(spec, target) for spec in specs]
    manifest = {
        "schema_version": "1.0.0",
        "dataset": "fafb_flywire",
        "materialization_version": 783,
        "data_origin": "biological_flywire_v783",
        "annotations_pinned_tag": FLYWIRE_ANNOTATIONS_TAG,
        "annotations_pinned_commit": FLYWIRE_ANNOTATIONS_COMMIT,
        "acquired_utc": datetime.now(UTC).isoformat(),
        "artifacts": records,
    }
    manifest_path = target / "dataset_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
