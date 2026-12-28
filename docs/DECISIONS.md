# Architecture Decision Records (ADRs)

## ADR-001: Python 3.11/3.13 + `uv` Lockfile & Minimal Stack
- **Context:** The system runs on macOS ARM64 with Python 3.11.15, 3.13.5, and 3.15.3 installed; scientific dependencies (`numpy`, `scipy`, `pandas`, `pyarrow`, `duckdb`, `navis`, `caveclient`, `fafbseg`) lag behind Python 3.15 pre-releases.
- **Decision:** Target Python `>=3.11,<3.14` (pinned via `uv` to 3.13 or 3.11) for maximum wheel compatibility across `navis`, `caveclient`, `fafbseg`, `duckdb`, and `pyarrow`.
- **Consequences:** Ensures reproducible `uv.lock` resolution without C-extension build failures.

## ADR-002: Lossless String Representation for 64-bit Segment IDs at Serialization Boundaries
- **Context:** FlyWire root IDs (e.g., `720575940626745392`, ~18 digits) exceed IEEE-754 `Number.MAX_SAFE_INTEGER` (`9007199254740991`), causing silent corruption in JavaScript/Neuroglancer and JSON parsers that coerce to float64.
- **Decision:** Validate segment IDs as 64-bit positive integers internally, and keep them that way in Parquet `int64`/`uint64` columns. The canonical JSON exports (`plan.json`, `manifest.json`, `scene.json`, and CLI JSON) serialize `root_id` and `supervoxel_id` as decimal strings, with the integer validation still applied.

## ADR-003: Fail-Closed Default Resolution Policy (`fail_closed`)
- **Context:** `fafbseg.flywire.update_ids` defaults to selecting the candidate root with maximum L2 overlap during 1-to-many splits, masking biological fragmentation.
- **Decision:** Default `ResolutionPolicy.mode` to `"fail_closed"`, quarantining any 1-to-many split or ambiguous candidate set as `AMBIGUOUS` unless the user explicitly selects `"quarantine_with_candidates"` or `"largest_l2_diagnostic"`.

## ADR-004: Independent Verification Engine Decoupled from Execution
- **Context:** Self-reported success from query executors misses silent empty results, snapshot drift, and filter contradictions.
- **Decision:** Implement `flywire_agent.verification` as a standalone module inspecting inputs, plan, raw provenance metadata, entity statuses, graph invariants, QC outputs, manifest hashes, and scene coordinates independently.

## ADR-005: Read-Only Static + CAVE + Synthetic Adapter Abstraction
- **Context:** Live CAVE access requires user credentials absent in default offline CI/workspaces, while public `v783` Zenodo/GitHub releases provide open static biological data.
- **Decision:** Implement a unified `ConnectomeAdapter` protocol supporting `synthetic_fixture`, `static_release` (local Parquet/Feather/TSV/CSV), `historical_snapshot`, and `live_cave` modes, with strict capability gating and zero silent mode fallback.
