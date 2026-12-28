# `flywire-agent`

Reproducible, uncertainty-aware circuit analysis across evolving connectomes.

`flywire-agent` is a read-only computational-neuroscience framework for analysing neural circuits in electron-microscopy connectomes, starting with the adult *Drosophila* brain (FAFB/FlyWire). It focuses on the parts of connectome analysis that are easy to get wrong: reconciling neuron IDs that change between data releases, tracing multi-hop pathways while keeping track of what was left out, flagging morphology that looks like a reconstruction error, checking results independently of the code that produced them, and recording enough provenance to re-run a query later and get the same answer.

> [!NOTE]
> This project is infrastructure for auditing circuits and making the results reproducible. It does **not** simulate consciousness, implement mind uploading, or perform whole-brain emulation.

## What's in it

- **Resolver (`flywire_agent.resolution`)** — Reconciles neuron identifiers across materialization snapshots under an explicit policy. The default (`fail_closed`) quarantines one-to-many splits rather than silently picking the largest L2 overlap. IDs are kept as lossless 64-bit decimal strings.
- **Tracer (`flywire_agent.connectivity`)** — Deterministic, bounded multi-hop traversal. Handles cycles, filters on neuropil, neurotransmitter and cleft score, keeps chemical synapses separate from aggregated anatomical edges, and reports completeness metadata so truncation is never silent.
- **Cell-type aggregation (`flywire_agent.connectivity.type_aggregation`)** — Sums synapses across every neuron pair of a cell type, which recovers distributed weak pathways that per-pair `top_k` truncation drops (for example `LPLC2 → DNp01`: `1080` synapses over `189` cell pairs). Labelling is field-aware (it coalesces `cell_type` and `hemibrain_type`), and a separate verifier re-derives the totals independently.
- **Morphology QC (`flywire_agent.morphology`)** — Skeleton morphometrics: `cable_length_um`, Strahler order, branch/leaf ratios, connected components, soma checks, synapse-attachment consistency, compared against cell-type and superclass reference strata.
- **Verifier (`flywire_agent.verification`)** — Runs after execution and checks the result against snapshot consistency, filter invariants, aggregation sums and coordinate spaces. It disambiguates negative results, reporting one of `SUCCESS`, `SUCCESS_WITH_WARNINGS`, `AMBIGUOUS`, `PARTIAL`, `UNAVAILABLE`, `FAILED_VERIFICATION`, or `FAILED`.
- **Provenance (`flywire_agent.provenance`)** — Writes a canonical bundle (`manifest.json`, `plan.json`, Parquet tables, `qc-report.json`, `verification.json`, `report.md`, `scene.json`) with SHA-256 verification, and keeps replay separate from cross-version migration.
- **Neuroglancer export (`flywire_agent.visualization`)** — Viewer-state JSON and URLs with validated coordinates and explicit `4x4x40nm`-vs-physical-unit metadata.
- **Benchmark (`benchmarks/`)** — A frozen 15-task pilot benchmark and a 6-method baseline comparison harness.
- **Optional orchestration and UI (`orchestration/`, `ui/`)** — A schema-constrained LangGraph workflow that runs no arbitrary code and leaves the core LLM-free, plus an optional Streamlit workspace.

## Quickstart

```bash
# Install locked environment
uv sync --python 3.11 --extra dev --extra llm

# Inspect environment & dataset status
uv run flywire-agent doctor
uv run flywire-agent datasets list

# Run the full test suite (57 offline tests; the opt-in live CAVE test is skipped without a token)
uv run pytest -v

# Run a deterministic verified query and write provenance artifacts
uv run flywire-agent run \
  --question "Trace LC4 downstream to DNp01" \
  --root-id 720575940990000001 \
  --out-dir artifacts/lc4_demo

# Recover a distributed type-to-type pathway that per-pair top_k drops
uv run flywire-agent type-connectivity \
  --cell-type LPLC2 --partner-type DNp01 \
  --mode static_release --static-dir data/flywire_v783 --min-type-total 1

# Verify cryptographic hashes and replay
uv run flywire-agent verify artifacts/lc4_demo
uv run flywire-agent replay artifacts/lc4_demo

# Run the pilot benchmark and the ablations
uv run flywire-agent benchmark
uv run python experiments/run_ablations.py
```

## Documentation Index

- **Research validation:** [Problem Statement](docs/research/problem-statement.md), [Literature Review](docs/research/literature-review.md), [Tools Comparison](docs/research/existing-tools-comparison.md), [Research Gap](docs/research/research-gap.md), [Hypotheses](docs/research/hypotheses.md), [References](docs/research/references.bib)
- **Engineering:** [Architecture](docs/ARCHITECTURE.md), [Decisions](docs/DECISIONS.md), [Datasets](docs/DATASETS.md), [Dataset Access](docs/DATASET_ACCESS.md), [CLI & API](docs/CLI_API.md), [Known Limitations](docs/KNOWN_LIMITATIONS.md), [Ethics](docs/ETHICS.md), [Changelog](CHANGELOG.md)
- **Evaluation and manuscript:** [Validation](docs/VALIDATION.md), [Benchmark Spec](docs/BENCHMARK_SPEC.md), [Test Report](docs/TEST_REPORT.md), [Experiment Log](docs/EXPERIMENT_LOG.md), [Manuscript Draft](docs/manuscript/paper.md)
