# Changelog

## Unreleased

- Cell-type-aggregated connectivity: a new `type-connectivity` command and `CellTypeConnectivityAnalyzer`, with a separate verifier that re-derives the totals from source. It sums synapses across every neuron pair of a cell type, which recovers distributed pathways the per-pair ranking drops. On v783, `LPLC2 → DNp01` comes back as 1080 synapses across 189 cell pairs (max single pair 16), where the plain per-neuron trace returns nothing.
- Repository put under version control.

## 0.1.0

First working version. Read-only, offline-first, FAFB/FlyWire v783.

- Identifier reconciliation across snapshots with a fail-closed default that quarantines ambiguous splits instead of silently picking the largest overlap.
- Bounded multi-hop connectivity traversal with cycle handling, neuropil/neurotransmitter/cleft filters, and explicit completeness metadata.
- Skeleton morphology QC stratified by cell type and superclass.
- An independent verifier that runs after execution and disambiguates negative results.
- Provenance bundles (`manifest.json`, `plan.json`, Parquet tables, report, scene) with SHA-256 verification, and a replay-vs-migration distinction.
- Coordinate-validated Neuroglancer scene/URL export.
- A 15-task offline benchmark plus a baseline comparison harness.
- Optional LangGraph planning layer that emits typed plans only; the core stays LLM-free.

Validated against FlyWire v783 (16.8M edges, 139,255 neurons) and 160 real skeletons. Numbers are in [docs/VALIDATION.md](docs/VALIDATION.md).
