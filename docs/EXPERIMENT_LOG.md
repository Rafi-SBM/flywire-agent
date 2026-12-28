# Experiment Log

## Experiment 001: synthetic benchmark and ablations (`2026-12-21`)
- **Script:** `uv run python experiments/run_ablations.py`
- **Artifact:** `experiments/results/ablation_results.json`
- **Scope:** 14 controlled synthetic FAFB drift/QC tasks + 1 verified `v783` biological annotation excerpt (`CB15`). Sample size $n=15$; do not generalize beyond evaluated cases.

### 1. Synthetic benchmark, 15 tasks

Methods 1 to 3 are simple stand-ins written for this benchmark. They are not runs of CAVEclient, fafbseg or Codex, and the tasks were designed by the same person as the tool, so read this as a regression test and not as a comparison with other software.

| Method | Uncaught Failures | Silent Wrong IDs | Ambiguity Recall | Mapping Coverage | Top-$k$ Precision / Recall | Edge Agreement | QC F1 | Provenance / Scene | Latency p50 / p95 (ms) | Peak Traced Mem (KB) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `1_unpinned_lookup` | 1 | 3 | 0.00 | 0.9444 | 0.8125 / 0.8750 | 0.8333 | 0.00 | 0.00 / 0.00 | 1.77 / 717.49 | 27937.58 |
| `2_largest_overlap` | 1 | 2 | 0.00 | 1.0000 | 0.9375 / 1.0000 | 1.0000 | 0.00 | 0.00 / 0.00 | 1.71 / 19.99 | 394.69 |
| `3_static_export` | 0 | 3 | 0.00 | 0.9444 | 0.8125 / 0.8750 | 0.8333 | 0.00 | 0.00 / 0.00 | 1.66 / 11.88 | 140.80 |
| `4_flywire_no_self_heal` | 0 | 0 | 0.00 | 0.9444 | 0.8750 / 0.8750 | 0.8333 | 1.00 | 1.00 / 1.00 | 39.56 / 71.31 | 1632.72 |
| `5_flywire_full_deterministic` | 0 | 0 | 1.00 | 1.0000 | 1.0000 / 1.0000 | 1.0000 | 1.00 | 1.00 / 1.00 | 39.52 / 67.72 | 1548.22 |
| `6_flywire_orchestrated` | 0 | 0 | 1.00 | 1.0000 | 1.0000 / 1.0000 | 1.0000 | 1.00 | 1.00 / 1.00 | 64.88 / 2422.36 | 39684.77 |

*(Human intervention rate = `0.1333` [2/15 tasks] for `5_flywire_full_deterministic` and `6_flywire_orchestrated`, corresponding to the 2 split ambiguity quarantine tasks `CB04` and `CB05`.)*

### 2. Controlled ablation findings
- **QC stratification (`super_class` vs. naive `min_cable_length >= 60 um`):**
  - Stratified QC: `TP=3, FP=0, FN=0, TN=2`, **F1 = 1.00** (preserves compact `KCab-p` Kenyon cell).
  - Global threshold: `TP=3, FP=2, FN=0, TN=0`, **F1 = 0.75** (`FP=2` false positives on valid compact neurons).
- **Ambiguity policy (`fail_closed` vs. `largest_l2_diagnostic`):**
  - `fail_closed`: quarantined 2/2 split tasks, 0 auto-selections.
  - `largest_l2_diagnostic`: quarantined 0/2, auto-selected 2/2 split candidates (reproducing silent split-selection risk).
- **Replay vs. cross-version migration (`v783` -> `v810`):**
  - Exact `v783` replay: `exact_replay_edge_match = true`.
  - Migration to `v810`: reconciled `720575940990000001 -> 720575940990810001`, flagged `is_migration = true`, and detected edge divergence (`migration_edge_match_with_v783 = false`).
- **Cache and hop scaling:**
  - Cold cache write/miss: `0.428 ms` vs. warm cache hit: `0.070 ms`.
  - Multi-hop cycle convergence: `hops=1` (3 nodes, 2 edges, 20.99 ms), `hops=2` (5 nodes, 5 edges, 20.97 ms), `hops=3` (5 nodes, 5 edges, 20.58 ms).
- **Deterministic vs. orchestrated edge parity:** `true`.

## Experiment 002: real morphological QC (`2026-12-21`)
- **Script:** `uv run python experiments/run_real_morphology_qc.py`
- **Artifact:** `experiments/results/real_morphology_qc.json`
- **Summary:** [VALIDATION.md](VALIDATION.md)
- **Real data:** 40 verified FlyWire `v783` skeletons from `https://storage.googleapis.com/flywire_v141_m783` (`skeletons_mip_1`) + `flywire_annotations@v2.1.0` (`ebd66db2596f`).
- **Key results:**
  - Unhealed `skeletons_mip_1` under synthetic defaults (`max_components=1`, `max_short_terminal_fraction=0.35`): **91.67% FPR** (11/12) on `proofread_standard` and **100.0% FPR** (8/8) on `compact_valid`, due to unhealed thin-process breaks (up to 24 components) and natural `<1.5 um` dendritic twigs (~47–51% of leaves).
  - NAVis MST-healed (`max_dist=5 um`) with calibrated twig tolerance (`max_components=2`, `max_short_terminal_fraction=0.75`): **0.0% FPR** on `proofread_standard` (0/12) and `compact_valid` (0/8); 10/10 `biological_outlier_bio` labeled `structurally_unusual_valid`; **0/10 (`0.0` recall)** on `biological_outlier_seg` when `status` metadata is hidden (`healed_outlier_seg_topology_only_recall = 0.0`).
  - Controlled synthetic perturbations on 8 real healed skeletons + 8 real healed controls: **TP=8, FP=0, FN=0, TN=8 (Precision=1.0, Recall=1.0, F1=1.0)**. Clearly separated from biological `outlier_seg` recall.

## Experiment 003: 18 queries on real v783 data (`2026-12-21`)
- **Scripts:** `benchmarks/bio_runner.py`, `experiments/run_bio_baselines.py`
- **Artifacts:** `experiments/results/bio_benchmark/bio_results.json`, `experiments/results/bio_baselines_and_ablations.json`
- **Real data:** Verified Zenodo `10676866` `proofread_connections_783.feather` (`16,847,997` edges, `md5:f48f972d262323a102aed49af1396b8a`), `proofread_root_ids_783.npy` (`139,255`), `flywire_annotations@v2.1.0` (`139,255`).
- **Results (`16` bio + `2` invalid controls):**
  - `4_flywire_full_verified` & `5_flywire_orchestrated`: `1.0000` exact edge agreement (`0` missing, `0` extra), `1.00` top-$k$ F1, `2/2` invalid controls rejected (`0` false successes); bio p50 latency `237.19 ms` (`4_flywire_full_verified`), `+148.15 ms` overhead vs `3_deterministic_core_only` (`89.04 ms`).
  - `2_one_hop_lookup` (one hop only, no ID check, so these scores follow from how it was built): `0.8750` edge agreement, `0.7670` top-$k$ F1, `20` missing / `50` extra edges, `0/2` invalid controls rejected (`1` false success on invalid ID `BIO17`, silently ignored `min_cleft_score` on `BIO18`).
  - **Literature check:** `0.3333` (`1/3`) top-25 `DNp01` hit rate (`BIO01` found `DNp01` at 14 syn; `9/10` sampled `LPLC2` cells synapse onto `DNp01` at `2–8` syn/cell, pruned out by unaggregated `top_k=25`).

## Experiment 004: independent 160-neuron morphology and multimodal QC (`2026-12-21`)
- **Script:** `uv run python experiments/run_morphology_validation.py`
- **Artifact:** `experiments/results/morphology_validation.json`
- **Setup:** Disjoint `n=80` calibration / `n=80` held-out real `v783` skeletons (`flywire_v141_m783`) + `(4,4,40)` nm soma voxel conversion + real chemical synapse degrees (`proofread_connections_783.feather`); strictly zero target `status` leakage.
- **Results:**
  - Healing masking (`n=160`): raw FPR `0.50` -> `1 um` `0.1636` -> `5 um` `0.00`; `outlier_seg` component recall `0.76` -> `0.26` -> `0.00`.
  - Held-out (`n=80`) rule baselines: frozen hand-rule baseline `F1=0.1379` (`0.08` recall), non-target metadata `F1=0.2778` (`0.20` recall), topology-only `F1=0.1429` (`0.08` recall), geometry-only `F1=0.0690` (`0.04` recall). Adding Modality 8 cut multimodal abstention `28.75% -> 6.25%` (`0.00%` FPR).
  - Pure-NumPy balanced L2 Logistic Regression (16 blind features): **`TP=22, FP=19, FN=3, TN=36`**, **`Recall=0.8800` (`CI95 [0.700, 0.958]`)**, **`F1=0.6667`**, `FPR=0.3455`.
  - Separate synthetic perturbations on held-out real skeletons (`n=32`): `TP=16, FP=2, FN=0, TN=14` (`F1=0.9412`).

## Experiment 005: old IDs in a new release (`2026-12-28`)
- **Question:** if a script uses v630 neuron IDs on v783 data, does it fail, or does it return a wrong answer?
- **Script:** `uv run python experiments/run_version_drift.py`
- **Artifact:** `experiments/results/version_drift_630_783.json`
- **Data:** annotations v1.1.0 and v2.1.0, edges for v630 and v783 from Shiu et al. (2024). The v783 edges equal the Zenodo release on all 15,091,983 pairs.
- **Result:** it returns a wrong answer. 17.1% of IDs are stale, 68.8% of type-to-type connections differ from their v630 count by more than 10%, and 14.5% vanish. With mapped IDs it is 0.6% and none.
- **Write-up:** [VERSION_DRIFT.md](VERSION_DRIFT.md)
