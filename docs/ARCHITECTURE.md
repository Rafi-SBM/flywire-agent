# System Architecture

## 1. The deterministic pipeline, end to end

```
Research Question (CLI / Python API / Optional LLM Planner)
        │
        ▼
  Typed Execution Plan (ExecutionPlan schema, validated before execution)
        │
        ▼
  Version-aware entity resolution
  ├── Explicit (dataset, materialization_version, utc_timestamp, mode)
  ├── Policy: fail_closed (default) | quarantine_ambiguous | auto_largest_l2
  └── Outputs lossless 64-bit string IDs + split/merge/ambiguity provenance
        │
        ▼
  Deterministic circuit traversal
  ├── Direct, upstream, downstream, multi-hop, common partners, shortest paths
  ├── Strict separation: chemical synapses vs. aggregated edges vs. NT predictions
  └── Deterministic sort/tie-breaking + completeness/truncation metadata
        │
        ▼
  Morphological quality control
  ├── Skeleton morphometrics (cable length, branches, leaves, Strahler, components)
  ├── Cell-type / superclass-stratified reference distributions
  └── Uncertainty labels (never treats heuristic QC as proof of correctness)
        │
        ▼
  Independent verification
  ├── Decoupled from planner and executor
  ├── Verifies IDs, snapshots, filters, edges, QC, coordinates, manifests
  └── Explicit status: SUCCESS | SUCCESS_WITH_WARNINGS | AMBIGUOUS | PARTIAL | UNAVAILABLE | FAILED_VERIFICATION | FAILED
        │
        ▼
  Provenance manifest and serialization
  ├── manifest.json, plan.json, entities.parquet, edges.parquet
  ├── qc-report.json, verification.json, report.md, scene.json
  └── Cryptographic SHA-256 hashes + replay vs. cross-version migration metadata
        │
        ▼
  Coordinate-validated visualization
  └── Neuroglancer viewer-state JSON with explicit coordinate space & units
```

## 2. Core invariants

1. **LLM-free core.** Every scientific computation, verification rule, and provenance check runs without an LLM.
2. **Fail-closed snapshots and ambiguity.** Historical snapshots never silently fall back to the latest one, and ambiguous split/merge mappings fail closed by default.
3. **Lossless 64-bit IDs.** Root IDs and supervoxel IDs are held internally as exact integers/strings and serialized as JSON strings in `scene.json`, `manifest.json`, and API output, so IEEE-754 rounding can't corrupt them.
4. **Read-only.** The framework never modifies public connectome annotations, ChunkedGraph segmentations, or proofreading state.
5. **Coordinate-space hygiene.** Voxel (`4x4x40 nm`), physical (`nm`, `um`), and template (`FAFB14.1`, `JRC2018F`) spaces are tagged on every spatial record and validated before rendering.
