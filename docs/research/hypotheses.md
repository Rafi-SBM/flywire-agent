# Research Question and Falsifiable Hypotheses

## 1. Primary research question

> Can an uncertainty-aware, version-controlled circuit analysis framework improve the reliability, reproducibility, and morphological quality assessment of multi-step biological neural circuit queries across evolving connectome datasets?

## 2. Primary hypothesis ($H_1$)

Explicit identifier reconciliation, deterministic execution, uncertainty propagation, and morphological anomaly detection reduce silent analysis failures and improve reproducibility compared with conventional connectome analysis workflows.

### Null hypothesis ($H_0$)

Adding policy-driven identifier reconciliation, independent verification, canonical provenance manifests, and cell-type-stratified morphological QC produces no statistically or practically significant reduction in silent wrong-ID mappings, uncaught failure rates, or replay irreproducibility relative to conventional `CAVEclient` / `fafbseg-py` workflows.

## 3. Sub-hypotheses

1. **$H_{1a}$ (Identifier Reconciliation & Ambiguity Handling):**  
   Fail-closed policy reconciliation (the resolver) eliminates silent wrong-ID mappings during simulated and historical split/merge drift (target: 0 silent wrong-ID mappings) compared with unpinned queries or default largest-L2-overlap auto-resolution, at the cost of a bounded, explicit human-intervention/quarantine rate on genuinely ambiguous splits.
2. **$H_{1b}$ (Independent Verification & Negative-Result Disambiguation):**  
   An independent verification stage (the verifier) achieves higher detection of silent empty-result errors, snapshot mismatches, pagination truncations, and coordinate-unit mismatches than unverified baseline execution.
3. **$H_{1c}$ (Stratified Morphological QC):**  
   Cell-type/superclass-stratified topological QC (morphology QC) achieves higher F1 score in identifying synthetic segmentation perturbations (truncations, false merges, orphan fragments) and known FlyWire `outlier_seg` neurons without falsely flagging compact valid cell types (e.g., Kenyon cells) than universal global thresholds.
4. **$H_{1d}$ (Typed LLM Orchestration vs. Unconstrained Baseline):**  
   Constraining an optional LLM planner to emit typed query schemas validated by the deterministic core achieves equivalent output determinism and zero fabricated IDs/weights compared with LLM-free CLI execution, while reducing invalid queries compared with unconstrained code-generating baselines.

## 4. Variables, controls, and baselines

- **Independent variables (the factors we ablate):**
  - Version reconciliation mode (`none` vs. `auto_largest_overlap` vs. `fail_closed_policy`).
  - Ambiguity handling (`ignore` vs. `explicit_quarantine`).
  - Morphological QC (`off` vs. `global_thresholds` vs. `stratified_reference`).
  - Snapshot binding (`live_unpinned` vs. `pinned_snapshot_replay`).
  - Orchestration mode (`deterministic_plan` vs. `typed_llm_plan`).
- **Baselines:**
  1. Conventional direct `CAVEclient` query scripts (version-unpinned or naively version-pinned).
  2. `fafbseg-py` version-aware scripts (using default `update_ids` behavior).
  3. Reproducible static export workflow (Codex/Zenodo-style static table lookup without reconciliation/QC/verifier).
  4. `flywire-agent` deterministic engine without self-healing reconciliation.
  5. `flywire-agent` complete deterministic engine.
  6. `flywire-agent` complete engine with optional typed LLM orchestration.
- **Outcomes we measure (on the the benchmark pilot, $n = 15$ tasks plus synthetic ablations):**
  - Uncaught execution failures (count & rate).
  - Silent wrong-ID mappings (count & rate; proposed research target: 0).
  - Ambiguity detection precision and recall.
  - Top-$k$ partner precision, recall, and agreement (proposed research target: $\ge 95\%$ under matched definitions).
  - Edge-weight agreement under identical synapse aggregation rules.
  - Morphological QC precision, recall, and F1 (separately on synthetic perturbations and biological `outlier_seg` benchmarks).
  - Historical replay reproducibility rate and provenance completeness (% of required manifest fields present and hash-verified).
  - Scene coordinate validity rate.
  - Resource metrics: API call count, CPU/memory, cold/warm cache p50/p95 latency, and LLM token cost (when enabled).

## 5. What would falsify this

We **reject or revise** the primary hypothesis ($H_1$) if any of the following holds under controlled evaluation on the frozen the benchmark tasks:

1. **No reliability gain:** The complete deterministic engine fails to reduce silent wrong-ID mappings or uncaught failures compared with conventional `fafbseg-py` / `CAVEclient` baselines.
2. **Too much false quarantine:** Fail-closed reconciliation achieves zero silent errors only by rejecting/quarantining $> 50\%$ of unambiguous valid biological queries.
3. **Harmful or non-predictive QC:** Stratified morphology QC exhibits F1 $\le$ global threshold baselines or flags $> 20\%$ of validated non-outlier compact neurons (e.g., Kenyon cells) as segmentation errors.
4. **Reproducibility failure:** Replaying a verified provenance manifest on archived/pinned data fails to reproduce identical entity, edge, and hash outputs.
5. **Sample-size caution:** Because the the benchmark pilot comprises 15 primary tasks, results will be reported with exact counts, confidence intervals where appropriate, and explicit warnings against over-generalizing beyond evaluated pathways.
