# Validation

What has actually been checked, with the numbers. Everything here is offline against the public
FlyWire v783 release unless it says otherwise. Live CAVE validation is not included (see the end).

## Dataset

Run against the verified Zenodo `10676866` `proofread_connections_783.feather`
(`852,022,274` bytes, `md5:f48f972d262323a102aed49af1396b8a`, `16,847,997` neuron-neuropil edges).
It lines up 100% (`138,639/138,639` roots) with `flywire_annotations@v2.1.0` (`139,255` proofread
neurons). Morphology work uses 160 real GCS `mip_1` skeletons from `flywire_v141_m783`, split into
disjoint `n=80` calibration and `n=80` held-out sets.

## Connectivity

On 16 biological queries plus 2 invalid controls, the full resolver + verifier path gives:

- `1.0000` edge-weight agreement with an independent PyArrow/Pandas reference (`0` missing, `0`
  extra edges), top-k precision/recall/F1 all `1.00`.
- Both invalid controls rejected (`2/2`), no false successes.
- An unverified `fafbseg`-style script on the same inputs: `0.8750` agreement, `20` missing / `50`
  extra edges, and `0/2` controls rejected (one false success, one silently ignored filter).

The verifier and provenance add `148.15 ms` of median latency and take provenance completeness from
`0.0` to `1.0`.

### Cell-type aggregation

Reference agreement is not the same as finding the right biological partners. For the same 210
`LPLC2` neurons, the standard per-neuron trace (`min_synapses=5`, `top_k=25`) returns **0**
`LPLC2 → DNp01` edges: it ranks `3931` candidate pairs and keeps the top 25, and every individual
`LPLC2 → DNp01` pair (max 16 synapses) falls below that cut. Cell-type aggregation recovers the
pathway in full: **1080 synapses across 189 connected cell pairs** (mean 5.7/pair), independently
verified.

## Morphology QC

- Healing trade-off (`n=160`): unhealed `skeletons_mip_1` flag `50.0%` of valid neurons as anomalous
  (`comp > 2`); NAVis `5 um` MST healing removes those false positives (`0.0%`) but also drops
  component-based `outlier_seg` recall from `76.0%` to `0.0%`.
- Blind held-out (`n=80`, no `status` leakage): single-rule thresholds reach only `0.04–0.20`
  recall (`F1 = 0.069–0.278`). A balanced L2 logistic regression over 16 features reaches `0.8800`
  recall (`F1 = 0.6667`, `FPR = 0.3455`). This is why automated morphology QC is triage support, not
  proof that a reconstruction is correct.
- Controlled synthetic perturbations on held-out real skeletons (`n=32`): `F1 = 0.9412`, `Recall =
  1.0000`, kept separate from the biological `outlier_seg` numbers.

## Reproducibility

- `ruff` (0 errors), `mypy` (0 errors), `pytest` (57 passed, 1 skipped).
- Fresh isolated `uv.lock` environment reproduces the suite.
- Adversarial checks pass 7/7 (exact replay match, corrupted-artifact detection, rejection of
  missing/malformed/checksum-mismatched/unsupported datasets, bounded API retries).

## Live CAVE

Not validated. Live `flywire_fafb_production` snapshot and lineage checks need a user-configured
CAVE token (`~/.cloudvolume/secrets/cave-secret.json` or `CAVE_TOKEN`/`FLYWIRE_API_TOKEN`). Without
it, live snapshot availability, split/merge lineage, and cross-version drift stay untested. See
[DATASET_ACCESS.md](DATASET_ACCESS.md).
