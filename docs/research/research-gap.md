# Research Gap: What Is Genuinely New, and What We Reuse

## 1. What we reuse (already solved elsewhere)

To keep the novelty claims honest, here is what already exists in the connectomics ecosystem and is simply **reused** or **integrated** by `flywire-agent`:

- **Low-level CAVE & ChunkedGraph transport:** Handled by `CAVEclient` (Dorkenwald et al., 2025).
- **Root ID lineage & L2 overlap primitives:** Handled by `fafbseg-py` (`get_lineage_graph`, `update_ids`, `find_common_time`) and `CAVEclient.chunkedgraph`.
- **Skeleton morphometrics & coordinate transforms:** Handled by `NAVis` (cable length, Strahler order, branch/leaf topology) and `flybrains` (FAFB14.1 / JRC2018 template registrations).
- **Static bulk data distribution:** Handled by `flyconnectome/flywire_annotations` (GitHub) and Zenodo (`10676866`, `10877326`), plus FlyWire Codex exports.
- **Natural-language workflow generation & MCP integration:** Already implemented in Coda (`coda.science`) and general agent frameworks; merely wrapping CAVEclient/fafbseg in an LLM is **not** a scientific contribution.

## 2. The gaps we actually address

From the literature and tooling audit, five gaps remain that no existing tool handles as one integrated, testable system:

### Gap 1: Silent optimism in identifier reconciliation
- **Existing behavior:** `fafbseg.flywire.update_ids` defaults to picking the candidate root with the largest L2 overlap during one-to-many splits, returning a scalar confidence value without halting downstream connectivity queries. Ad hoc scripts either crash on expired IDs or silently continue with partial fragments.
- **Gap:** No standard workflow enforces **policy-governed, fail-closed entity resolution** that distinguishes unchanged IDs, clean merges, one-to-many splits, many-to-one merges, and ambiguous mappings, quarantining ambiguous biological identities rather than letting them silently corrupt multi-hop graphs.

### Gap 2: No independent verification or negative-result disambiguation
- **Existing behavior:** `CAVEclient` and `fafbseg-py` return empty DataFrames or truncated results without semantic verification across the pipeline. An empty partner list cannot be automatically distinguished from an expired `root_id`, an unavailable materialization snapshot, a pagination limit, or a contradictory filter.
- **Gap:** An **independent verification engine** decoupled from the query planner and executor that cross-checks snapshot consistency, lossless 64-bit ID integrity, filter semantics, synapse-to-edge aggregation invariants, completeness metadata, and coordinate-unit consistency, outputting structured statuses (`SUCCESS`, `SUCCESS_WITH_WARNINGS`, `AMBIGUOUS`, `PARTIAL`, `UNAVAILABLE`, `FAILED_VERIFICATION`, `FAILED`).

### Gap 3: Morphological QC not coupled to multi-hop queries
- **Existing behavior:** Morphology QC (`NAVis` metrics, `NEURD` mesh cleaning, manual `outlier_seg`/`outlier_bio` flags) is typically run as a separate, ad hoc preprocessing step—or omitted entirely during connectivity traversals—or relies on fixed thresholds that misclassify naturally compact neurons (e.g., Kenyon cells or optic-lobe intrinsic cells).
- **Gap:** Integrating **cell-type/superclass-stratified morphological anomaly detection** directly into circuit traversal so every neuron in a multi-hop pathway carries explicit reconstruction-uncertainty labels (`verified_segmentation_issue`, `suspected_morphological_anomaly`, `insufficient_information`, `structurally_unusual_valid`, `human_review_required`).

### Gap 4: Canonical provenance that separates replay from cross-version migration
- **Existing behavior:** Reproducibility currently means saving a Python/R script with an integer `client.version = 783`. If that CAVE snapshot is later retired or unavailable, or if a user runs the script against a newer snapshot, there is no standardized manifest verifying input/output hashes, distinguishing exact deterministic replay from cross-version migration, or detecting local archival requirements.
- **Gap:** A canonical provenance bundle (`manifest.json`, `plan.json`, Parquet tables, verification report, scene JSON) with schema versioning and cryptographic integrity checks.

### Gap 5: No controlled benchmark for version drift and silent-failure rates
- **Existing behavior:** Connectomics benchmarks focus on segmentation accuracy (CREMI, SNEMI), cell-type matching, or multimodal visual proofreading (`ConnectomeBench`). No controlled benchmark systematically measures **silent mapping errors, ambiguity detection, negative-result misclassifications, and top-k partner drift** across direct `CAVEclient`, `fafbseg-py`, and uncertainty-aware pipelines.
- **Gap:** the benchmark, pairing real published *Drosophila* pathways (derived from primary literature and `v783` data) with controlled synthetic version-drift and morphological-perturbation suites.

## 3. Possible upstream contributions

Beyond `flywire-agent` itself, a few concrete upstream improvements fall out of this work, which we could propose after validation (never unprompted):
- Explicit `on_ambiguous="raise" | "quarantine" | "largest_l2"` policy flags in `fafbseg.flywire.update_ids`.
- Standardized lossless string `root_id` export options in Neuroglancer state builders and CAVE-derived JSON serializers.
