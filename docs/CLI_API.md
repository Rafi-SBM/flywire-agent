# CLI and Python API Reference

## CLI commands (`uv run flywire-agent ...`)

- `doctor` — Check Python, the scientific libraries, CAVE token status, and the local static `v783` data directory.
- `datasets list` / `datasets inspect <dataset>` — Show the dataset capability registry and coordinate units.
- `snapshots list --mode <mode>` — List the materialization snapshots available in a given mode.
- `resolve` — Run the resolver. Takes `--root-id`, `--cell-type`, `--supervoxel`, `--source-version`, `--version`, `--policy`.
- `remap <old_table> <new_table>`: Move root IDs from one release to another using two annotation tables. Takes `--ids <file>` or `--root-id`, and `--out` for a CSV. Exits with 4 if any ID could not be mapped.
- `trace` — Run the tracer (`downstream`, `upstream`, `both`, `common_partners`, `shortest_paths`) with `--hops`, `--min-synapses`, `--top-k`.
- `type-connectivity` — Run cell-type-aggregated connectivity. Takes `--cell-type`, `--direction`, `--partner-type`, `--min-pair-synapses`, `--min-type-total`, `--top-k-types`, and `--out` for a result + verification JSON.
- `qc` — Run stratified morphology QC (`--stratify-by cell_type|super_class|global`).
- `run` — Run the full deterministic pipeline and write `manifest.json`, `plan.json`, `entities.parquet`, `edges.parquet`, `qc-report.json`, `verification.json`, `report.md`, and `scene.json`.
- `verify <bundle_dir>` — Check the SHA-256 hashes and plan integrity of an artifact bundle.
- `render <bundle_dir> [--url]` — Inspect `scene.json` or generate a Neuroglancer URL.
- `replay <bundle_dir> [--migrate-to <version>]` — Replay a saved run deterministically, or explicitly migrate it to a newer snapshot.
- `compare <bundle_a> <bundle_b>` — Compare edge sets, weights, and statuses across two run bundles.
- `benchmark` — Run the pilot benchmark across all 6 baselines.

## Exit codes
- `0`: `SUCCESS` or `SUCCESS_WITH_WARNINGS`
- `1`: `FAILED` or `FAILED_VERIFICATION`
- `2`: `AMBIGUOUS` (fail-closed quarantine)
- `3`: `UNAVAILABLE` (missing snapshot or auth)
- `4`: `PARTIAL` (pagination/limit truncation)
