# Research Manuscript Draft: Reliable, Reproducible Circuit Analysis Across Evolving Connectomes

> [!IMPORTANT]
> **Status:** Research manuscript (`v0.3`, written after the main empirical work). The synthetic, offline, biological static-release (`v783`), morphological-validation, and blocked live-CAVE results are kept strictly separate and checked against the repository's execution artifacts. This draft has **not** been peer reviewed, is **not** biological whole-brain emulation, and leaves out live CAVE production validation until the user supplies credentials.

## 1. Abstract
Large EM connectomes such as FlyWire (FAFB `v783`) keep changing as proofreading continues, which causes identifier drift, split/merge ambiguity, skeleton-fragmentation artifacts, and undocumented snapshot mismatches. We present `flywire-agent`, an open-source, read-only framework that ties together policy-driven identifier reconciliation (the resolver), deterministic bounded circuit traversal (the tracer), stratified and multimodal morphological QC (morphology QC / `MultimodalNeuronQC`), SHA-256 provenance manifests (the provenance bundle), an independent post-execution verifier (`IndependentVerifier`), coordinate-validated Neuroglancer export (scene export), and an optional schema-constrained LangGraph orchestration layer. We evaluated it on pinned FlyWire `v783` (`16,847,997` verified edges across `139,255` neurons, and `160` real GCS `mip_1` skeletons split into disjoint `n=80` calibration and `n=80` held-out sets) and on the 15-task synthetic drift suite (the pilot benchmark). Three results stand out. First, `flywire-agent` produces no silent wrong-ID mappings (`0` vs `3` in naive baselines), reaches `1.0000` edge-weight agreement (`0` missing / `0` extra edges), and rejects every invalid control (`2/2` vs `0/2` for an unverified `fafbseg`-style script) across all 16 biological queries in the biological benchmark. Second, NAVis 5 um MST skeleton healing cuts false-positive fragmentation flags on valid neurons from `50.0%` to `0.0%` (`n=160`), but at the same time collapses raw component recall on real `outlier_seg` neurons from `76.0%` to `0.0%`. Third, with no `status` label leakage, single-modality morphological rules reach only `0.04–0.20` blind held-out recall (`F1 = 0.069–0.278`), whereas a balanced L2 logistic regression over 16 non-target geometric and topological features lifts blind recall to `0.8800` (`F1 = 0.6667`, `FPR = 0.3455`). That last result is the argument for statistical triage plus human review, not autonomous proof that a reconstruction is correct.

## 2. Introduction & 3. Scientific Background
Summarises FAFB EM acquisition [Zheng et al., 2018], the FlyWire `v783` whole-brain reconstruction [Dorkenwald et al., 2024; Schlegel et al., 2024], synaptic neurotransmitter classification [Eckstein et al., 2024], ChunkedGraph version dynamics [Dorkenwald et al., 2025], and connectome-constrained brain modelling [Shiu et al., 2024; Lappalainen et al., 2024]. Full bibliography in [references.bib](../research/references.bib).

## 4. Related Work & Precise Differentiation
- **What we reuse:** `CAVEclient`, `fafbseg-py`, `NAVis` (`TreeNeuron`, MST healing, Strahler index), `flybrains`, DuckDB/PyArrow, and the open Zenodo/GitHub releases (`10676866`, `flywire_annotations@v2.1.0`).
- **Adjacent projects:** `Coda` (`coda.science`) gives visual query tools, R/Python export, and MCP/AI assistance; `NEURD` [Celii et al., 2025] targets 3D surface-mesh proofreading in mammalian connectomes; `natverse` provides morphological and bridging workflows.
- **What is actually new here:** (1) a `fail_closed` default that quarantines ambiguous one-to-many splits instead of silently taking the largest-L2-overlap candidate; (2) a decoupled `IndependentVerifier` that enforces schema and filter checks and disambiguates negative results (`genuine_zero_connectivity` vs unresolved IDs, snapshots, or pagination truncation); (3) cryptographic replay-vs-migration manifests (`plan_hash_sha256`, `verify_artifact_bundle`); and (4) a measurement of how much skeleton healing masks real defects, and where rule-based detection gives way to statistical detection, on real biological `v783` `outlier_seg` neurons.

## 5. Research Question & 6. Hypotheses
Asks whether explicit identifier reconciliation, deterministic bounded execution, independent verification, and uncertainty-aware QC cut silent analysis failures and improve reproducibility compared with conventional scripts on evolving connectomes ([hypotheses.md](../research/hypotheses.md)).

## 7. System Architecture & 8. Experimental Methodology
See [ARCHITECTURE.md](../ARCHITECTURE.md), [PHASE_24_DATASET_VERIFICATION.md](../VALIDATION.md), and [BIOLOGICAL_CIRCUIT_SPEC.md](../research/BIOLOGICAL_CIRCUIT_SPEC.md).

## 9. Real Biological the biological benchmark Results (`FlyWire v783`, n=18)
Run directly against the verified Zenodo `10676866` `proofread_connections_783.feather` (`852,022,274` bytes, `md5:f48f972d262323a102aed49af1396b8a`, `16,847,997` neuron-neuropil edges), which aligns 100% (`138,639/138,639` roots) with `flywire_annotations@v2.1.0` (`139,255` proofread neurons) (experiments/results/bio_benchmark/bio_results.json)):

| Method | Bio Edge Agree (`n=16`) | Top-$k$ Precision / Recall / F1 | Missing / Extra Edges | Invalid Controls Rejected (`n=2`) | False Successes | Provenance | Bio Latency p50 / p95 (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `1_independent_direct_static` | `1.0000` | `1.00 / 1.00 / 1.00` | `0 / 0` | `2 / 2` | `0` | `0.00` | `243.29 / 769.96` |
| `2_fafbseg_style_script` | `0.8750` | `0.7103 / 0.8728 / 0.7670` | `20 / 50` | `0 / 2` | `1` | `0.00` | `49.25 / 103.07` |
| `3_deterministic_core_only` | `1.0000` | `1.00 / 1.00 / 1.00` | `0 / 0` | `2 / 2` | `0` | `0.00` | `89.04 / 172.77` |
| `4_flywire_full_verified` | `1.0000` | `1.00 / 1.00 / 1.00` | `0 / 0` | `2 / 2` | `0` | `1.00` | `237.19 / 22206.58` |
| `5_flywire_orchestrated` | `1.0000` | `1.00 / 1.00 / 1.00` | `0 / 0` | `2 / 2` | `0` | `1.00` | `268.21 / 23307.22` |

**Reference agreement is not literature sensitivity (a negative finding):** `4_flywire_full_verified` agreed `100%` (`1.0000` F1) with the independent PyArrow/Pandas reference under identical traversal semantics, but top-25 retrieval of published members reached only `0.3333` (`1/3`). `LC4 -> DNp01` (`720575940633580384 -> 720575940622838154`, `14` synapses) ranked inside `top_k=25` (`BIO01`), whereas `9/10` sampled `LPLC2` neurons synapsed onto `DNp01` at `2–8` synapses per individual pair (`48` synapses total) and were pushed below stronger partners (`16–65` syn) by unaggregated `top_k=25` ranking (`BIO02`, `BIO03`). Cell-type aggregation addresses this case directly.

## 10. Morphological & Multimodal QC Results (`n=160` Real `v783` Skeletons + Separate `n=32` Perturbations)
Across disjoint calibration (`n=80`) and held-out (`n=80`) populations from `flywire_v141_m783`, with FAFB `(4, 4, 40)` nm voxel soma coordinates scaled cleanly to nanometres and `proofread_connections_783.feather` degrees enabled (experiments/results/morphology_validation.json)):
1. **The healing trade-off (`n=160`):** Unhealed `skeletons_mip_1` have `5.41` mean components (`50.0%` normal/bio FPR at `comp > 2`). NAVis `5 um` MST healing removes the false positives (`0.0%` FPR) but drops component-based `outlier_seg` recall from `76.0%` (`raw`) to `26.0%` (`1 um`) to `0.0%` (`5 um`).
2. **Blind held-out performance (`n=80`, no `status` leakage):** Hand-tuned single-modality thresholds give low recall (`0_frozen_phase19`: `0.08` recall, `F1=0.1379`; `1_nontarget_metadata`: `0.20` recall, `F1=0.2778`; `2_topology_only`: `0.08` recall, `F1=0.1429`; `3_geometry_only`: `0.04` recall, `F1=0.0690`). Adding Modality 8 (`connectivity_consistency`) cut multimodal abstentions from `28.75%` to `6.25%` (`5/80`) at `0.00%` FPR. A leakage-free balanced L2 logistic regression over 16 skeleton features reached **`0.8800` recall** (`TP=22, FP=19, FN=3, TN=36`, `F1=0.6667`, `FPR=0.3455`).
3. **Separate controlled perturbations (`n=32`):** Truncations and multi-component orphan cuts on real held-out normal skeletons gave `TP=16, FP=2, FN=0, TN=14` (`F1=0.9412`, `Recall=1.0000`), kept strictly apart from the biological `outlier_seg` claims.

## 11. Ablations, Investigator Workflow, & Reproducibility
- **Verifier ablation on the biological benchmark:** Adding `IndependentVerifier` + morphology QC + the provenance bundle + scene export costs `148.15 ms` of median latency (`89.04 -> 237.19 ms`) and raises provenance completeness from `0.0` to `1.0`.
- **Synthetic drift ablations (the pilot benchmark):** Reconfirmed `fail_closed` vs `largest_l2_diagnostic` split handling, stratified `super_class` QC (`F1=1.00` vs `0.75` global), deterministic replay vs `v810` migration divergence, and `100%` deterministic/orchestrated edge parity (experiments/results/bio_baselines_and_ablations.json)).
- **End-to-end workflow:** The full `LC4 -> DNp01` bundle verified its cryptographic hashes, replayed exactly from a cold cache (`25==25`), flagged `DNp01`'s 22 unhealed components transparently as `SUCCESS_WITH_WARNINGS`, exported a valid `gs://flywire_v141_m783` Neuroglancer scene, and cleanly rejected invalid IDs, splits, and unsupported cleft filters as `FAILED`/`AMBIGUOUS`.
- **Reproducibility and QA:** `ruff` (0 errors), `mypy` (0 errors, 48 files), `pytest -v` (`50 passed, 1 skipped`), a fresh isolated `uv.lock` venv (`50 passed, 1 deselected`, `188` packages), and 7/7 adversarial checks passed.

## 12. Limitations, Threats to Validity, and Future Work
1. **Live CAVE validation is blocked:** Production `flywire_fafb_production` snapshot and lineage verification is **blocked** until the user configures CAVE credentials ([VALIDATION.md](../VALIDATION.md)).
2. **Modality 7 (`synaptic_spatial_distribution`) is not loaded locally:** It needs the optional 9.49 GB `flywire_synapses_783.feather` table, which stays gated under local storage limits.
3. **Limits on statistical generalisation:** the biological benchmark covers `n=18` targeted queries, the pilot benchmark covers `n=15` synthetic/excerpt cases, and held-out morphology covers `n=80` skeletons. Report Wilson confidence intervals and don't over-generalise past them.
4. **Anatomy is not function:** Chemical synapse counts do not measure electrical synapses, physiological conductances, or causal behaviour.
5. **Future work:** Multi-connectome adapters (`BANC`, `FANC`, `MaleCNS`, `MICrONS`), live CAVE split/merge validation once credentials are configured, and NBLAST/mesh-feature integration (`NEURD`) to close the `0.3455` blind morphology FPR gap.

## 13. References
See [references.bib](../research/references.bib).
