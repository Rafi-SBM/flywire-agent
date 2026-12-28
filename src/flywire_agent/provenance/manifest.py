"""Canonical provenance manifest generation, Parquet serialization, and hash verification."""

from __future__ import annotations

import importlib.metadata
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from flywire_agent import __version__
from flywire_agent.schemas.common import CoordinateMetadata, DatasetMode, ExecutionStatus
from flywire_agent.schemas.plan import ExecutionPlan
from flywire_agent.schemas.results import (
    ConnectivityResult,
    ExecutionManifest,
    PipelineRunBundle,
    QCReport,
    ResolutionReport,
    VerificationReport,
)
from flywire_agent.storage.cache import canonical_json_dumps, sha256_file, sha256_json

TRACKED_PACKAGES = [
    "pydantic",
    "numpy",
    "scipy",
    "pandas",
    "pyarrow",
    "duckdb",
    "networkx",
    "navis",
    "caveclient",
    "fafbseg",
    "flybrains",
    "typer",
]


def _get_dependency_versions() -> dict[str, str]:
    versions: dict[str, str] = {}
    for pkg in TRACKED_PACKAGES:
        try:
            versions[pkg] = importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            continue
    return versions


def _get_git_commit() -> str | None:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=2.0,
        ).strip()
        return out or None
    except (OSError, subprocess.SubprocessError):
        return None


def build_manifest(
    *,
    run_id: str,
    plan: ExecutionPlan,
    resolution: ResolutionReport,
    graph: ConnectivityResult,
    coordinate_metadata: CoordinateMetadata,
    api_request_metadata: list[dict[str, Any]],
    duration_sec: float,
    verification_status: ExecutionStatus,
    warnings: list[str],
    errors: list[str],
    replay_requires_local_archive: bool = False,
    created_utc: datetime | None = None,
) -> ExecutionManifest:
    """Create canonical ExecutionManifest recording full provenance."""
    plan_payload = plan.model_dump(mode="json")
    plan_hash = sha256_json(plan_payload)
    orig_ids = sorted(
        {e.original_root_id for e in resolution.entities if e.original_root_id is not None}
    )
    reconciled_ids = sorted(
        {e.resolved_root_id for e in resolution.entities if e.resolved_root_id is not None}
    )
    is_migration = bool(
        plan.target_snapshot is not None
        and plan.target_snapshot.materialization_version != plan.snapshot.materialization_version
    )
    active_snap = plan.target_snapshot or plan.snapshot
    return ExecutionManifest(
        run_id=run_id,
        created_utc=created_utc or datetime.now(UTC),
        question=plan.question,
        plan_hash_sha256=plan_hash,
        dataset=active_snap.dataset,
        datastack=active_snap.datastack,
        mode=active_snap.mode,
        materialization_version=active_snap.materialization_version,
        materialization_utc=active_snap.utc_timestamp,
        release_tag=active_snap.release_tag,
        table_versions=active_snap.table_versions,
        original_root_ids=orig_ids,
        reconciled_root_ids=reconciled_ids,
        coordinate_metadata=coordinate_metadata,
        resolution_policy=plan.resolution_policy.mode.value,
        dependency_versions=_get_dependency_versions(),
        git_commit=_get_git_commit(),
        package_version=__version__,
        random_seed=plan.random_seed,
        api_request_metadata=api_request_metadata,
        completeness=graph.completeness,
        input_hashes={"plan_sha256": plan_hash},
        output_hashes={},
        execution_duration_sec=round(duration_sec, 6),
        is_replay=active_snap.is_replay,
        is_migration=is_migration or active_snap.is_migration,
        replay_requires_local_archive=replay_requires_local_archive,
        warnings=list(warnings),
        errors=list(errors),
        verification_status=verification_status,
    )


def render_markdown_report(
    *,
    plan: ExecutionPlan,
    resolution: ResolutionReport,
    graph: ConnectivityResult,
    qc: QCReport,
    verification: VerificationReport,
    manifest: ExecutionManifest,
) -> str:
    """Build the Markdown run report: what was asked, what came back, and how sure we are."""
    is_synthetic = manifest.mode == DatasetMode.SYNTHETIC_FIXTURE
    data_banner = (
        "SYNTHETIC TEST FIXTURE (Not biological FlyWire observations)"
        if is_synthetic
        else f"BIOLOGICAL DATASET ({manifest.dataset.value}, mode={manifest.mode.value})"
    )
    lines = [
        f"# Run `{manifest.run_id}`",
        "",
        f"- **Data Provenance:** {data_banner}",
        f"- **Question:** {plan.question}",
        f"- **Snapshot:** `v{manifest.materialization_version}` (`{manifest.datastack}`)",
        f"- **Verification Status:** **{verification.overall_status.value}**",
        f"- **Resolution Policy:** `{manifest.resolution_policy}`",
        f"- **Execution Mode:** {'Replay' if manifest.is_replay else ('Migration' if manifest.is_migration else 'Primary Query')}",
        "",
        "## 1. Neuron IDs",
        "",
        "| Original Input | Status | Resolved Root ID | Confidence | Cell Type | Note |",
        "| :--- | :--- | :--- | :---: | :--- | :--- |",
    ]
    for e in resolution.entities:
        rid_str = f"`{e.resolved_root_id}`" if e.resolved_root_id else "_quarantined/none_"
        note = e.ambiguity_reason or ""
        lines.append(
            f"| `{e.original_input}` | `{e.status.value}` | {rid_str} | {e.mapping_confidence:.2f} | "
            f"{e.cell_type or '-'} | {note} |"
        )

    lines.extend(
        [
            "",
            "## 2. Connections",
            "",
            "> [!NOTE]",
            "> The edge weights below are anatomical chemical **synapse counts** (`synapse_count`) and predicted neurotransmitters. They are not measured physiological conductances, and they say nothing about causal necessity.",
            "",
            f"- **Seed Root IDs:** {', '.join(f'`{r}`' for r in graph.seed_root_ids) or 'None'}",
            f"- **Nodes:** {len(graph.node_ids)} | **Edges:** {len(graph.edges)} | **Pagination Complete:** {graph.completeness.pagination_complete}",
        ]
    )
    if graph.completeness.empty_result_reason:
        lines.append(f"- **Empty Result Reason:** `{graph.completeness.empty_result_reason}`")
    if graph.edges:
        lines.extend(
            [
                "",
                "| Hop | Pre Root ID | Post Root ID | Synapses | Predicted NT | Neuropils |",
                "| :---: | :--- | :--- | :---: | :--- | :--- |",
            ]
        )
        for edge in graph.edges[:50]:
            np_str = ", ".join(f"{k}:{v}" for k, v in edge.neuropil_breakdown.items())
            lines.append(
                f"| {edge.hop} | `{edge.pre_root_id}` | `{edge.post_root_id}` | "
                f"{edge.synapse_count} | {edge.predicted_nt or '-'} | {np_str} |"
            )

    lines.extend(["", "## 3. Skeleton checks", ""])
    if qc.results:
        lines.extend(
            [
                "| Root ID | Cell Type | QC Status | Cable (um) | Components | Soma | Anomalies |",
                "| :--- | :--- | :--- | :---: | :---: | :---: | :--- |",
            ]
        )
        for q in qc.results:
            lines.append(
                f"| `{q.root_id}` | {q.cell_type or '-'} | `{q.qc_status.value}` | "
                f"{q.metrics.cable_length_um:.1f} | {q.metrics.connected_components} | "
                f"{q.metrics.has_soma_annotation} | {', '.join(q.anomalies) or 'None'} |"
            )
    else:
        lines.append("_No QC results generated._")

    lines.extend(["", "## 4. Checks on this result", ""])
    if verification.negative_result_disambiguation:
        lines.append(
            f"- **Negative Result Disambiguation:** `{verification.negative_result_disambiguation}`"
        )
    for chk in verification.checks:
        icon = "PASS" if chk.passed else ("WARN" if chk.severity == "warning" else "FAIL")
        lines.append(f"- **[{icon}] `{chk.name}`:** {chk.message}")

    return "\n".join(lines) + "\n"


def _entities_to_parquet(resolution: ResolutionReport, out_path: Path) -> None:
    rows = []
    for e in resolution.entities:
        rows.append(
            {
                "dataset": e.dataset.value,
                "source_materialization": e.source_materialization,
                "target_materialization": e.target_materialization,
                "original_input": e.original_input,
                "input_kind": e.input_kind,
                "original_root_id": str(e.original_root_id) if e.original_root_id else None,
                "resolved_root_id": str(e.resolved_root_id) if e.resolved_root_id else None,
                "mapping_method": e.mapping_method,
                "mapping_confidence": float(e.mapping_confidence),
                "status": e.status.value,
                "ambiguity_reason": e.ambiguity_reason,
                "cell_type": e.cell_type,
                "super_class": e.super_class,
                "top_nt": e.top_nt,
            }
        )
    schema = pa.schema(
        [
            ("dataset", pa.string()),
            ("source_materialization", pa.int64()),
            ("target_materialization", pa.int64()),
            ("original_input", pa.string()),
            ("input_kind", pa.string()),
            ("original_root_id", pa.string()),
            ("resolved_root_id", pa.string()),
            ("mapping_method", pa.string()),
            ("mapping_confidence", pa.float64()),
            ("status", pa.string()),
            ("ambiguity_reason", pa.string()),
            ("cell_type", pa.string()),
            ("super_class", pa.string()),
            ("top_nt", pa.string()),
        ]
    )
    table = pa.Table.from_pylist(rows, schema=schema)
    pq.write_table(table, out_path)


def _edges_to_parquet(graph: ConnectivityResult, out_path: Path) -> None:
    rows = []
    for edge in graph.edges:
        rows.append(
            {
                "pre_root_id": str(edge.pre_root_id),
                "post_root_id": str(edge.post_root_id),
                "hop": int(edge.hop),
                "synapse_count": int(edge.synapse_count),
                "neuropil_breakdown_json": canonical_json_dumps(edge.neuropil_breakdown),
                "pre_cell_type": edge.pre_cell_type,
                "post_cell_type": edge.post_cell_type,
                "predicted_nt": edge.predicted_nt,
                "predicted_nt_conf": edge.predicted_nt_conf,
                "mean_cleft_score": edge.mean_cleft_score,
            }
        )
    schema = pa.schema(
        [
            ("pre_root_id", pa.string()),
            ("post_root_id", pa.string()),
            ("hop", pa.int32()),
            ("synapse_count", pa.int64()),
            ("neuropil_breakdown_json", pa.string()),
            ("pre_cell_type", pa.string()),
            ("post_cell_type", pa.string()),
            ("predicted_nt", pa.string()),
            ("predicted_nt_conf", pa.float64()),
            ("mean_cleft_score", pa.float64()),
        ]
    )
    table = pa.Table.from_pylist(rows, schema=schema)
    pq.write_table(table, out_path)


def dataset_file_hashes(data_dir: Path | str | None) -> dict[str, Any]:
    """Hashes of the dataset files, as recorded when they were downloaded and checked.

    Read from ``dataset_manifest.json``. Files are not hashed again on every run (the edge table
    is 852 MB); a file whose size no longer matches the record is reported as changed.
    """
    path = Path(data_dir) / "dataset_manifest.json" if data_dir else None
    if path is None or not path.exists():
        return {}
    out: dict[str, Any] = {}
    for item in json.loads(path.read_text(encoding="utf-8")).get("artifacts", []):
        local = path.parent / str(item.get("filename"))
        if not item.get("verified") or not local.exists():
            continue
        out[local.name] = {
            "sha256": item.get("sha256"),
            "source": item.get("source_name"),
            "size_matches_record": local.stat().st_size == item.get("actual_bytes"),
        }
    return out


def write_artifact_bundle(bundle: PipelineRunBundle, out_dir: Path | str) -> ExecutionManifest:
    """Write all canonical provenance artifacts and embed SHA-256 output hashes."""
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)

    plan_path = target / "plan.json"
    entities_path = target / "entities.parquet"
    edges_path = target / "edges.parquet"
    qc_path = target / "qc-report.json"
    verif_path = target / "verification.json"
    report_path = target / "report.md"
    scene_path = target / "scene.json"
    manifest_path = target / "manifest.json"

    plan_path.write_text(
        json.dumps(bundle.plan.model_dump(mode="json"), indent=2, sort_keys=True),
        encoding="utf-8",
    )
    _entities_to_parquet(bundle.resolution, entities_path)
    _edges_to_parquet(bundle.graph, edges_path)
    qc_path.write_text(
        json.dumps(bundle.qc.model_dump(mode="json"), indent=2, sort_keys=True),
        encoding="utf-8",
    )
    verif_path.write_text(
        json.dumps(bundle.verification.model_dump(mode="json"), indent=2, sort_keys=True),
        encoding="utf-8",
    )
    report_path.write_text(bundle.report_markdown, encoding="utf-8")
    scene_path.write_text(
        json.dumps(bundle.scene, indent=2, sort_keys=True),
        encoding="utf-8",
    )

    artifact_files = {
        "plan.json": plan_path,
        "entities.parquet": entities_path,
        "edges.parquet": edges_path,
        "qc-report.json": qc_path,
        "verification.json": verif_path,
        "report.md": report_path,
        "scene.json": scene_path,
    }
    output_hashes = {name: sha256_file(p) for name, p in artifact_files.items()}
    # Names only, so a bundle can be moved or shared without carrying local paths.
    artifact_paths = {name: name for name in (*artifact_files, "manifest.json")}

    updated_manifest = bundle.manifest.model_copy(
        update={"output_hashes": output_hashes, "artifact_paths": artifact_paths}
    )
    manifest_path.write_text(
        json.dumps(updated_manifest.model_dump(mode="json"), indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return updated_manifest


def verify_artifact_bundle(bundle_dir: Path | str) -> tuple[bool, list[str]]:
    """Verify cryptographic integrity of all artifacts recorded in manifest.json."""
    target = Path(bundle_dir)
    manifest_path = target / "manifest.json"
    if not manifest_path.exists():
        return False, ["manifest.json is missing."]
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest = ExecutionManifest.model_validate(data)
    issues: list[str] = []

    plan_path = target / "plan.json"
    if not plan_path.exists():
        issues.append("plan.json missing.")
    else:
        plan_data = json.loads(plan_path.read_text(encoding="utf-8"))
        actual_plan_hash = sha256_json(plan_data)
        if actual_plan_hash != manifest.plan_hash_sha256:
            issues.append(
                f"plan.json hash mismatch: expected {manifest.plan_hash_sha256}, got {actual_plan_hash}"
            )

    for rel_name, expected_hash in manifest.output_hashes.items():
        file_path = target / rel_name
        if not file_path.exists():
            issues.append(f"Artifact missing: {rel_name}")
            continue
        actual = sha256_file(file_path)
        if actual != expected_hash:
            issues.append(f"SHA-256 mismatch on {rel_name}: expected {expected_hash}, got {actual}")

    return len(issues) == 0, issues
