"""Typer + Rich research CLI for flywire-agent."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Literal

import typer
from rich.console import Console
from rich.table import Table

from flywire_agent import __version__
from flywire_agent.connectivity.type_aggregation import (
    CellTypeConnectivityAnalyzer,
    IndependentTypeAggregationVerifier,
)
from flywire_agent.datasets.base import create_adapter
from flywire_agent.datasets.errors import FlywireAgentDatasetError
from flywire_agent.datasets.fafb_cave import has_cave_token
from flywire_agent.datasets.registry import get_dataset_capability, list_dataset_capabilities
from flywire_agent.morphology.qc import MorphologyQC
from flywire_agent.pipeline import replay_bundle, run_pipeline
from flywire_agent.provenance.manifest import verify_artifact_bundle
from flywire_agent.resolution.remap import build_id_map, remap_ids
from flywire_agent.resolution.resolver import Resolver
from flywire_agent.schemas.common import (
    DatasetId,
    DatasetMode,
    ExecutionStatus,
    ResolutionPolicyMode,
    SnapshotContext,
    parse_segment_id,
)
from flywire_agent.schemas.plan import (
    EntityQuerySpec,
    ExecutionPlan,
    QCConfig,
    ResolutionPolicy,
    TraversalSpec,
    TypeAggregationSpec,
)
from flywire_agent.visualization.scene import encode_neuroglancer_url

app = typer.Typer(
    name="flywire-agent",
    help="Reproducible, uncertainty-aware circuit analysis across evolving connectomes.",
    no_args_is_help=True,
)
datasets_app = typer.Typer(help="Inspect dataset capabilities and metadata.")
snapshots_app = typer.Typer(help="Discover and inspect materialization snapshots.")
app.add_typer(datasets_app, name="datasets")
app.add_typer(snapshots_app, name="snapshots")

console = Console()


def _exit_code_for_status(status: ExecutionStatus) -> int:
    if status in (ExecutionStatus.SUCCESS, ExecutionStatus.SUCCESS_WITH_WARNINGS):
        return 0
    if status == ExecutionStatus.AMBIGUOUS:
        return 2
    if status == ExecutionStatus.UNAVAILABLE:
        return 3
    if status == ExecutionStatus.PARTIAL:
        return 4
    return 1


def _make_context(
    dataset: DatasetId,
    mode: DatasetMode,
    version: int | None,
    static_dir: Path | None,
) -> SnapshotContext:
    return SnapshotContext(
        dataset=dataset,
        mode=mode,
        materialization_version=version,
        archive_path=str(static_dir) if static_dir else None,
    )


@app.command()
def doctor() -> None:
    """Check Python environment, dependencies, CAVE credentials, and local static data."""
    table = Table(title=f"flywire-agent Doctor (v{__version__})")
    table.add_column("Component", style="cyan")
    table.add_column("Status", style="green")
    table.add_column("Details")

    table.add_row("Python", sys.version.split()[0], sys.executable)
    for mod in ("pydantic", "navis", "caveclient", "fafbseg", "duckdb", "pyarrow", "networkx", "langgraph"):
        try:
            __import__(mod)
            table.add_row(f"Package: {mod}", "OK", "Installed")
        except ImportError as exc:
            table.add_row(f"Package: {mod}", "MISSING", str(exc))

    cave_ok = has_cave_token()
    table.add_row(
        "CAVE Token",
        "PRESENT" if cave_ok else "ABSENT",
        "~/.cloudvolume/secrets/cave-secret.json or env" if cave_ok else "Offline synthetic & static modes ready; live CAVE requires token.",
    )
    default_static = Path("data/flywire_v783")
    table.add_row(
        "Static v783 Dir",
        "PRESENT" if default_static.exists() else "NOT FOUND",
        str(default_static),
    )
    console.print(table)


@datasets_app.command("list")
def datasets_list() -> None:
    """List registered connectome datasets and implementation status."""
    table = Table(title="Connectome Dataset Capability Registry")
    table.add_column("Dataset ID", style="cyan")
    table.add_column("Supported")
    table.add_column("Modes")
    table.add_column("Coordinate Space")
    for cap in list_dataset_capabilities():
        table.add_row(
            cap.dataset.value,
            "YES" if cap.supported else "NO (planned)",
            ", ".join(m.value for m in cap.supported_modes) or "-",
            cap.coordinate_metadata.space.value,
        )
    console.print(table)


@datasets_app.command("inspect")
def datasets_inspect(dataset: DatasetId = typer.Argument(...)) -> None:
    """Inspect detailed capabilities, coordinate units, and license metadata for a dataset."""
    cap = get_dataset_capability(dataset)
    console.print_json(json.dumps(cap.model_dump(mode="json"), indent=2))


@snapshots_app.command("list")
def snapshots_list(
    dataset: DatasetId = typer.Option(DatasetId.FAFB_FLYWIRE),
    mode: DatasetMode = typer.Option(DatasetMode.SYNTHETIC_FIXTURE),
    static_dir: Path | None = typer.Option(None),
) -> None:
    """List available materialization snapshots for a dataset mode."""
    ctx = _make_context(dataset, mode, None, static_dir)
    try:
        adapter = create_adapter(ctx, static_dir=static_dir)
        snaps = adapter.discover_snapshots()
    except FlywireAgentDatasetError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=3) from exc
    table = Table(title=f"Snapshots: {dataset.value} ({mode.value})")
    table.add_column("Version")
    table.add_column("UTC Timestamp")
    table.add_column("Available")
    table.add_column("Notes")
    for s in snaps:
        table.add_row(str(s.version), s.utc_timestamp.isoformat(), str(s.available), s.notes)
    console.print(table)


@app.command()
def resolve(
    root_ids: list[str] = typer.Option([], "--root-id", "-r", help="Root IDs to resolve."),
    cell_types: list[str] = typer.Option([], "--cell-type", "-c", help="Cell types to resolve."),
    supervoxels: list[str] = typer.Option([], "--supervoxel", "-s"),
    source_version: int | None = typer.Option(None, "--source-version"),
    target_version: int = typer.Option(783, "--version", "-v"),
    mode: DatasetMode = typer.Option(DatasetMode.SYNTHETIC_FIXTURE),
    policy: ResolutionPolicyMode = typer.Option(ResolutionPolicyMode.FAIL_CLOSED),
    static_dir: Path | None = typer.Option(None),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Run version-aware entity reconciliation."""
    ctx = _make_context(DatasetId.FAFB_FLYWIRE, mode, target_version, static_dir)
    spec = EntityQuerySpec(
        root_ids=[parse_segment_id(x) for x in root_ids],
        supervoxel_ids=[parse_segment_id(x) for x in supervoxels],
        cell_types=cell_types,
        source_materialization=source_version,
    )
    adapter = create_adapter(ctx, static_dir=static_dir)
    report = Resolver(adapter).resolve(spec, ctx, ResolutionPolicy(mode=policy))
    if json_out:
        console.print_json(json.dumps(report.model_dump(mode="json"), indent=2))
    else:
        table = Table(title=f"Resolution (v{target_version}, policy={policy.value})")
        table.add_column("Input")
        table.add_column("Status")
        table.add_column("Resolved ID")
        table.add_column("Conf")
        table.add_column("Note")
        for e in report.entities:
            table.add_row(
                e.original_input,
                e.status.value,
                str(e.resolved_root_id or "-"),
                f"{e.mapping_confidence:.2f}",
                e.ambiguity_reason or "",
            )
        console.print(table)
    if report.has_failures:
        raise typer.Exit(code=3)
    if report.has_ambiguities:
        raise typer.Exit(code=2)


@app.command()
def remap(
    old_table: Path = typer.Argument(..., exists=True, help="Annotation TSV your IDs came from."),
    new_table: Path = typer.Argument(..., exists=True, help="Annotation TSV of the target release."),
    ids_file: Path | None = typer.Option(None, "--ids", exists=True, help="Text file, one root ID per line."),
    root_ids: list[str] = typer.Option([], "--root-id", "-r"),
    out: Path | None = typer.Option(None, "--out", "-o", help="Write old_id,new_id,status CSV here."),
) -> None:
    """Move root IDs from one FlyWire release to another. Public files only, no CAVE token."""
    wanted = [parse_segment_id(x) for x in root_ids]
    if ids_file is not None:
        lines = ids_file.read_text(encoding="utf-8").split()
        wanted += [parse_segment_id(x.strip(",")) for x in lines if x.strip(",")]
    id_map = build_id_map(old_table, new_table)
    result = remap_ids(wanted, id_map) if wanted else id_map
    counts = {str(k): int(v) for k, v in result["status"].value_counts().items()}
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        result.to_csv(out, index=False)
    elif wanted:
        for old, new, status in result.itertuples(index=False):
            console.print(f"{old} -> {'-' if new is None or new != new else new} ({status})", highlight=False)
    console.print(", ".join(f"{k}: {v}" for k, v in counts.items()), highlight=False)
    unresolved = sum(v for k, v in counts.items() if k not in ("unchanged", "moved"))
    raise typer.Exit(code=4 if unresolved else 0)


@app.command()
def trace(
    root_ids: list[str] = typer.Option([], "--root-id", "-r"),
    cell_types: list[str] = typer.Option([], "--cell-type", "-c"),
    direction: Literal["downstream", "upstream", "both", "common_partners", "shortest_paths"] = typer.Option("downstream"),
    hops: int = typer.Option(1, min=1, max=4),
    min_synapses: int = typer.Option(5, min=1),
    top_k: int = typer.Option(25, min=1),
    version: int = typer.Option(783, "--version", "-v"),
    mode: DatasetMode = typer.Option(DatasetMode.SYNTHETIC_FIXTURE),
    static_dir: Path | None = typer.Option(None),
    out_dir: Path | None = typer.Option(None),
) -> None:
    """Run a full verified connectivity trace from seed root IDs or cell types."""
    plan = ExecutionPlan(
        question=f"Trace {direction} ({hops} hops, min_syn={min_synapses})",
        snapshot=_make_context(DatasetId.FAFB_FLYWIRE, mode, version, static_dir),
        entities=EntityQuerySpec(
            root_ids=[parse_segment_id(x) for x in root_ids],
            cell_types=cell_types,
        ),
        traversal=TraversalSpec(
            mode=direction,
            hops=hops,
            min_synapses=min_synapses,
            top_k=top_k,
        ),
    )
    bundle = run_pipeline(plan, static_dir=static_dir, out_dir=out_dir)
    console.print(f"[bold]Status:[/bold] {bundle.verification.overall_status.value}")
    console.print(f"[bold]Edges:[/bold] {len(bundle.graph.edges)} | [bold]Nodes:[/bold] {len(bundle.graph.node_ids)}")
    for e in bundle.graph.edges[:20]:
        console.print(f"  hop={e.hop} {e.pre_root_id} -> {e.post_root_id} (syn={e.synapse_count}, nt={e.predicted_nt})")
    raise typer.Exit(code=_exit_code_for_status(bundle.verification.overall_status))


@app.command()
def qc(
    root_ids: list[str] = typer.Option(..., "--root-id", "-r"),
    stratify_by: Literal["cell_type", "super_class", "global"] = typer.Option("super_class"),
    version: int = typer.Option(783, "--version", "-v"),
    mode: DatasetMode = typer.Option(DatasetMode.SYNTHETIC_FIXTURE),
    static_dir: Path | None = typer.Option(None),
) -> None:
    """Run MorphologyQC morphological anomaly detection on specified root IDs."""
    ctx = _make_context(DatasetId.FAFB_FLYWIRE, mode, version, static_dir)
    adapter = create_adapter(ctx, static_dir=static_dir)
    parsed = [parse_segment_id(x) for x in root_ids]
    anns = adapter.query_annotations(EntityQuerySpec(root_ids=parsed), ctx)
    known = {int(a["root_id"]) for a in anns}
    for rid in parsed:
        if rid not in known:
            anns.append({"root_id": rid})
    report = MorphologyQC(adapter).assess_neurons(anns, QCConfig(stratify_by=stratify_by), ctx)
    console.print_json(json.dumps(report.model_dump(mode="json"), indent=2))


@app.command(name="type-connectivity")
def type_connectivity(
    cell_types: list[str] = typer.Option(..., "--cell-type", "-c", help="Seed cell type(s)."),
    direction: Literal["downstream", "upstream"] = typer.Option("downstream"),
    min_pair_synapses: int = typer.Option(
        1, min=1, help="Per-pair floor (keep at 1 to preserve distributed weak pairs)."
    ),
    min_type_total: int = typer.Option(5, min=1, help="Min type-to-type aggregated synapses."),
    top_k_types: int = typer.Option(50, min=1),
    partner_type: list[str] = typer.Option(
        [], "--partner-type", "-p", help="Restrict partners to these cell type(s)."
    ),
    version: int = typer.Option(783, "--version", "-v"),
    mode: DatasetMode = typer.Option(DatasetMode.SYNTHETIC_FIXTURE),
    static_dir: Path | None = typer.Option(None),
    out: Path | None = typer.Option(None, "--out", help="Write result + verification JSON here."),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Cell-type-aggregated connectivity: recovers distributed weak pathways."""
    ctx = _make_context(DatasetId.FAFB_FLYWIRE, mode, version, static_dir)
    adapter = create_adapter(ctx, static_dir=static_dir)
    spec = TypeAggregationSpec(
        direction=direction,
        min_pair_synapses=min_pair_synapses,
        min_type_total_synapses=min_type_total,
        top_k_types=top_k_types,
        restrict_partner_cell_types=partner_type,
    )
    result = CellTypeConnectivityAnalyzer(adapter).analyze(cell_types, spec, ctx)
    verification = IndependentTypeAggregationVerifier().verify(
        adapter=adapter, result=result, spec=spec, context=ctx
    )
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)
        (out / "type_connectivity.json").write_text(
            json.dumps(result.model_dump(mode="json"), indent=2), encoding="utf-8"
        )
        (out / "type_verification.json").write_text(
            json.dumps(verification.model_dump(mode="json"), indent=2), encoding="utf-8"
        )
    if json_out:
        console.print_json(json.dumps(result.model_dump(mode="json"), indent=2))
    else:
        arrow = "->" if direction == "downstream" else "<-"
        console.print(
            f"[bold]Status:[/bold] {verification.overall_status.value} | "
            f"[bold]seed neurons:[/bold] {len(result.resolved_seed_neurons)} | "
            f"[bold]type edges:[/bold] {len(result.edges)}"
        )
        table = Table(title=f"Type-aggregated connectivity ({direction})")
        table.add_column("pre_type")
        table.add_column(arrow)
        table.add_column("post_type")
        table.add_column("total_syn", justify="right")
        table.add_column("pairs", justify="right")
        table.add_column("pre_x_post", justify="right")
        table.add_column("max_pair", justify="right")
        table.add_column("nt")
        for e in result.edges[:25]:
            table.add_row(
                e.pre_cell_type,
                arrow,
                e.post_cell_type,
                str(e.total_synapses),
                str(e.connected_pair_count),
                f"{e.distinct_pre_neurons}x{e.distinct_post_neurons}",
                str(e.max_single_pair_synapses),
                e.dominant_nt or "-",
            )
        console.print(table)
        for w in result.warnings:
            console.print(f"[yellow]warning:[/yellow] {w}")
    raise typer.Exit(code=_exit_code_for_status(verification.overall_status))


@app.command()
def run(
    question: str = typer.Option("Circuit analysis query", "--question", "-q"),
    root_ids: list[str] = typer.Option([], "--root-id", "-r"),
    cell_types: list[str] = typer.Option([], "--cell-type", "-c"),
    source_version: int | None = typer.Option(None, "--source-version"),
    version: int = typer.Option(783, "--version", "-v"),
    mode: DatasetMode = typer.Option(DatasetMode.SYNTHETIC_FIXTURE),
    policy: ResolutionPolicyMode = typer.Option(ResolutionPolicyMode.FAIL_CLOSED),
    direction: Literal["downstream", "upstream", "both", "common_partners", "shortest_paths"] = typer.Option("downstream"),
    hops: int = typer.Option(1, min=1, max=4),
    min_synapses: int = typer.Option(5, min=1),
    out_dir: Path = typer.Option(Path("artifacts/latest_run"), "--out-dir", "-o"),
    static_dir: Path | None = typer.Option(None),
) -> None:
    """Execute full deterministic pipeline and write canonical provenance artifacts."""
    plan = ExecutionPlan(
        question=question,
        snapshot=_make_context(DatasetId.FAFB_FLYWIRE, mode, version, static_dir),
        entities=EntityQuerySpec(
            root_ids=[parse_segment_id(x) for x in root_ids],
            cell_types=cell_types,
            source_materialization=source_version,
        ),
        resolution_policy=ResolutionPolicy(mode=policy),
        traversal=TraversalSpec(mode=direction, hops=hops, min_synapses=min_synapses),
    )
    bundle = run_pipeline(plan, static_dir=static_dir, out_dir=out_dir)
    console.print(f"[bold]Run ID:[/bold] {bundle.manifest.run_id}")
    console.print(f"[bold]Verification:[/bold] {bundle.verification.overall_status.value}")
    console.print(f"[bold]Artifacts written to:[/bold] {out_dir}")
    raise typer.Exit(code=_exit_code_for_status(bundle.verification.overall_status))


@app.command()
def verify(bundle_dir: Path = typer.Argument(...)) -> None:
    """Verify cryptographic hashes and manifest integrity of a saved run bundle."""
    ok, issues = verify_artifact_bundle(bundle_dir)
    if ok:
        console.print(f"[green]PASS:[/green] All hashes and plan digest verified in {bundle_dir}")
        raise typer.Exit(code=0)
    console.print(f"[red]FAILED:[/red] {issues}")
    raise typer.Exit(code=1)


@app.command()
def render(
    bundle_dir: Path = typer.Argument(...),
    show_url: bool = typer.Option(False, "--url"),
) -> None:
    """Inspect or export Neuroglancer URL from a saved run bundle's scene.json."""
    scene_path = bundle_dir / "scene.json"
    if not scene_path.exists():
        console.print(f"[red]scene.json not found in {bundle_dir}[/red]")
        raise typer.Exit(code=1)
    scene = json.loads(scene_path.read_text(encoding="utf-8"))
    if show_url:
        console.print(encode_neuroglancer_url(scene))
    else:
        console.print_json(json.dumps(scene, indent=2))


@app.command()
def replay(
    bundle_dir: Path = typer.Argument(...),
    out_dir: Path | None = typer.Option(None),
    migrate_to: int | None = typer.Option(None, "--migrate-to"),
    static_dir: Path | None = typer.Option(None),
) -> None:
    """Replay a recorded bundle deterministically (or explicitly migrate to a new snapshot)."""
    replayed, diff = replay_bundle(
        bundle_dir,
        static_dir=static_dir,
        out_dir=out_dir,
        allow_migration_to_version=migrate_to,
    )
    console.print_json(json.dumps(diff, indent=2))
    raise typer.Exit(code=_exit_code_for_status(replayed.verification.overall_status))


@app.command()
def compare(
    bundle_a: Path = typer.Argument(...),
    bundle_b: Path = typer.Argument(...),
) -> None:
    """Compare two run bundles (edges, resolved entities, verification statuses)."""
    import pyarrow.parquet as pq

    ma = json.loads((bundle_a / "manifest.json").read_text(encoding="utf-8"))
    mb = json.loads((bundle_b / "manifest.json").read_text(encoding="utf-8"))
    ea = {
        (r["pre_root_id"], r["post_root_id"], r["hop"]): r["synapse_count"]
        for r in pq.read_table(bundle_a / "edges.parquet").to_pylist()
    }
    eb = {
        (r["pre_root_id"], r["post_root_id"], r["hop"]): r["synapse_count"]
        for r in pq.read_table(bundle_b / "edges.parquet").to_pylist()
    }
    shared = set(ea) & set(eb)
    comparison = {
        "bundle_a": {"run_id": ma["run_id"], "version": ma["materialization_version"], "status": ma["verification_status"], "edges": len(ea)},
        "bundle_b": {"run_id": mb["run_id"], "version": mb["materialization_version"], "status": mb["verification_status"], "edges": len(eb)},
        "shared_edges": len(shared),
        "only_in_a": len(set(ea) - set(eb)),
        "only_in_b": len(set(eb) - set(ea)),
        "exact_weight_matches_on_shared": sum(1 for k in shared if ea[k] == eb[k]),
    }
    console.print_json(json.dumps(comparison, indent=2))


@app.command()
def benchmark(
    out_dir: Path = typer.Option(Path("benchmarks/reports/latest"), "--out-dir", "-o"),
) -> None:
    """Run the 15-task synthetic pilot benchmark and baseline comparison."""
    from benchmarks.runner import run_pilot_benchmark

    summary = run_pilot_benchmark(out_dir=out_dir)
    console.print_json(json.dumps(summary, indent=2))


@app.command("benchmark-bio")
def benchmark_bio(
    data_dir: Path = typer.Option(Path("data/flywire_v783"), "--data-dir", "-d"),
    out_dir: Path = typer.Option(Path("benchmarks/reports/bio"), "--out-dir", "-o"),
) -> None:
    """Run the 18-task biological benchmark against FlyWire v783."""
    from benchmarks.bio_runner import run_bio_benchmark

    summary = run_bio_benchmark(data_dir=data_dir, out_dir=out_dir)
    console.print_json(json.dumps(summary, indent=2))


def main() -> None:
    app()


if __name__ == "__main__":
    main()
