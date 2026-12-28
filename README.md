# `flywire-agent`

[![tests](https://github.com/Rafi-SBM/flywire-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Rafi-SBM/flywire-agent/actions/workflows/ci.yml)

Circuit queries on the FlyWire connectome that still give the right answer after the data changes.

A FlyWire neuron gets a new ID every time someone edits it. If you saved a list of IDs from release 630 and use it on release 783, 17% of the list is dead. Nothing crashes. You get an answer, and it is too small.

I measured how much too small. For 28,354 connections between cell types:

| Compared with the v630 count | Old IDs on v783 | IDs mapped to v783 |
| :--- | ---: | ---: |
| Changed by more than 10% | 68.8% | 0.6% |
| Connection gone completely | 14.5% | 0% |

The wiring barely changed between the two releases. The broken join is what looks like change. Method, checks and limits: [docs/VERSION_DRIFT.md](docs/VERSION_DRIFT.md).

![Synapses counted on v783 as a share of the v630 count](docs/figures/version_drift.svg)

To fix an old list, without a CAVE token:

```bash
uv run flywire-agent remap old_annotations.tsv new_annotations.tsv --ids my_ids.txt -o mapped.csv
```

The rest of the package runs circuit queries on a fixed release, checks the result, and saves everything needed to run it again. It only reads data. It looks at wiring diagrams, not at minds: there is no simulation of a brain or of consciousness here.

## What's in it

- **Resolver (`flywire_agent.resolution`):** Checks that neuron IDs belong to the release you are querying. If an ID was split into several, the default (`fail_closed`) stops and tells you instead of picking one. `remap` moves a whole list between releases. IDs are written as strings so JavaScript tools cannot round them.
- **Tracer (`flywire_agent.connectivity`):** Deterministic, bounded multi-hop traversal. Handles cycles, filters on neuropil, neurotransmitter and cleft score, keeps chemical synapses separate from aggregated anatomical edges, and reports completeness metadata so truncation is never silent.
- **Cell-type aggregation (`flywire_agent.connectivity.type_aggregation`):** Adds up synapses by cell type before ranking. The tracer keeps its `top_k` pairs over the whole query, so pathways made of many small connections can fall out of its list. Totals are recounted by separate code after each run.
- **Morphology QC (`flywire_agent.morphology`):** Skeleton morphometrics: `cable_length_um`, Strahler order, branch/leaf ratios, connected components, soma checks, synapse-attachment consistency, compared against cell-type and superclass reference strata.
- **Verifier (`flywire_agent.verification`):** Runs after execution and checks the result against snapshot consistency, filter invariants, aggregation sums and coordinate spaces. It disambiguates negative results, reporting one of `SUCCESS`, `SUCCESS_WITH_WARNINGS`, `AMBIGUOUS`, `PARTIAL`, `UNAVAILABLE`, `FAILED_VERIFICATION`, or `FAILED`.
- **Provenance (`flywire_agent.provenance`):** Writes a canonical bundle (`manifest.json`, `plan.json`, Parquet tables, `qc-report.json`, `verification.json`, `report.md`, `scene.json`) with SHA-256 verification, and keeps replay separate from cross-version migration.
- **Neuroglancer export (`flywire_agent.visualization`):** Viewer-state JSON and URLs with validated coordinates and explicit `4x4x40nm`-vs-physical-unit metadata.
- **Benchmark (`benchmarks/`):** 15 synthetic tasks and 18 on real v783 data, checked against a separate pandas implementation. The simple baselines in it are stand-ins written here, not runs of other packages.
- **Optional orchestration and UI (`orchestration/`, `ui/`):** A schema-constrained LangGraph workflow that runs no arbitrary code and leaves the core LLM-free, plus an optional Streamlit workspace.

## Quickstart

```bash
# Install locked environment
git clone https://github.com/Rafi-SBM/flywire-agent.git && cd flywire-agent
uv sync --python 3.11 --extra dev --extra llm

# Inspect environment & dataset status
uv run flywire-agent doctor
uv run flywire-agent datasets list

# Run the tests. They work offline; the live CAVE test is skipped without a token.
uv run pytest -v

# Run a deterministic verified query and write provenance artifacts
uv run flywire-agent run \
  --question "Trace LC4 downstream to DNp01" \
  --root-id 720575940990000001 \
  --out-dir artifacts/lc4_demo

# Synapses between two cell types (needs the v783 files, see docs/DATASET_ACCESS.md)
uv run flywire-agent type-connectivity \
  --cell-type LPLC2 --partner-type DNp01 \
  --mode static_release --static-dir data/flywire_v783 --min-type-total 1

# Verify cryptographic hashes and replay
uv run flywire-agent verify artifacts/lc4_demo
uv run flywire-agent replay artifacts/lc4_demo

# Benchmark and ablations
uv run flywire-agent benchmark
uv run python experiments/run_ablations.py
```

## Cite

Use [CITATION.cff](CITATION.cff), or the "Cite this repository" button on GitHub. Please also cite the data: Dorkenwald et al. (2024) and Schlegel et al. (2024) for FlyWire v783, and Shiu et al. (2024) if you use the v630 edges.

## Documents

- **Research validation:** [Problem Statement](docs/research/problem-statement.md), [Literature Review](docs/research/literature-review.md), [Tools Comparison](docs/research/existing-tools-comparison.md), [Research Gap](docs/research/research-gap.md), [Hypotheses](docs/research/hypotheses.md), [References](docs/research/references.bib)
- **Engineering:** [Architecture](docs/ARCHITECTURE.md), [Decisions](docs/DECISIONS.md), [Datasets](docs/DATASETS.md), [Dataset Access](docs/DATASET_ACCESS.md), [CLI & API](docs/CLI_API.md), [Known Limitations](docs/KNOWN_LIMITATIONS.md), [Ethics](docs/ETHICS.md), [Changelog](CHANGELOG.md)
- **Evaluation and manuscript:** [Old IDs in a new release](docs/VERSION_DRIFT.md), [Validation](docs/VALIDATION.md), [Benchmark Spec](docs/BENCHMARK_SPEC.md), [Test Report](docs/TEST_REPORT.md), [Experiment Log](docs/EXPERIMENT_LOG.md), [Manuscript Draft](docs/manuscript/paper.md)
