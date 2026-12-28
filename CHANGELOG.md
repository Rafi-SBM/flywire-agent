# Changelog

## 0.2.0 (28 December 2026)

Added
- `remap`: moves a list of neuron IDs from one FlyWire release to another using the public annotation tables. No CAVE token.
- A measurement of what happens when v630 IDs are used on v783 data. See [docs/VERSION_DRIFT.md](docs/VERSION_DRIFT.md).
- `type-connectivity`: synapse totals between cell types.
- Saved runs now record the SHA-256 of the dataset files they used, and no longer contain local file paths.
- CI runs on every push.

Corrected
- The benchmark baseline called "fafbseg-style" never ran `fafbseg`. It is renamed, and the claim that this package does better than fafbseg is withdrawn.
- The recount after `type-connectivity` used the same function as the count it was checking. It now has its own code, and a test that breaks the count on purpose.
- The LPLC2 to DNp01 example was presented as something neuron-level tracing cannot find. It is only hidden by the tracer's `top_k`, which applies to the whole query.
- One citation: CAVE is Dorkenwald et al. (2025), not Matsliah et al. (2024).

## 0.1.0 (21 December 2026)

First version. Read-only queries on FlyWire v783: ID checks, multi-hop tracing, skeleton QC, a verifier that runs after the query, saved runs with hashes, Neuroglancer links, a synthetic benchmark, and an optional LangGraph planner.
