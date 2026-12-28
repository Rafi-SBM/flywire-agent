# Benchmark Specification (Pilot-15)

## Purpose
Pilot-15 is a frozen 15-task benchmark. It checks circuit-analysis reliability, identifier reconciliation, morphological QC, provenance completeness, and scene-coordinate validity across 6 baseline and proposed configurations.

## Task categories (15 tasks)
- **Clean version-pinned queries (`CB01`):** Visual projection (`LC4`, `LPLC2`) -> Giant Fiber (`DNp01`).
- **Historical replay (`CB02`):** Exact `v783` `KCab-p` -> `MBON01` replay.
- **Stale ID merge (`CB03`):** `v630` -> `v783` many-to-one merge reconciliation.
- **Split ambiguity & policy (`CB04`, `CB05`):** 55%/45% and 92%/8% 1-to-many splits testing fail-closed quarantine vs. largest-L2 heuristics.
- **Retired snapshot (`CB06`):** Unavailable `v500` snapshot (verifying zero silent fallback).
- **Multi-hop & cycle handling (`CB07`):** 2-hop `EPG` <-> `PEN_a` loop without duplicate edges.
- **Filter semantics (`CB08`, `CB09`):** GABAergic `GNG` filtering and `LC4`+`LPLC2` common partners.
- **Negative-result disambiguation (`CB10`):** Genuine zero connectivity (`ISOLATED_ZERO_syn`) vs. invalid/ambiguous IDs.
- **Morphological QC (`CB11`, `CB12`):** Stratified negative control (`KCab-p`) and anomaly detection (`outlier_seg`, orphan fragment).
- **Scene & Provenance (`CB13`, `CB14`):** Lossless 64-bit Neuroglancer state JSON and manifest SHA-256 checks.
- **Biological `v783` excerpt (`CB15`):** Real verified root IDs from `flyconnectome/flywire_annotations` (`LC4`, `LPLC2`, `KCab-p`, `EPG`).

## Caveats
- 14 of the 15 tasks use controlled synthetic fixtures (`prefix 720575940990xxxxxx`) so the split/merge/perturbation ground truth is deterministic and offline. `CB15` is the one that tests real `v783` biological annotation records.
- This is a pilot. Don't read its results as holding beyond the pathways and failure modes it actually covers.
