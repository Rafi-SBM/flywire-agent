# Validation

What has been checked, and what the checks do and do not show. Everything is offline, on public FlyWire files. Live CAVE queries have not been tested.

## Data

- `proofread_connections_783.feather` from Zenodo `10676866`: 852,022,274 bytes, `md5:f48f972d262323a102aed49af1396b8a`, 16,847,997 neuron-neuropil rows. The file hash matches the published one.
- `flywire_annotations` v2.1.0: 139,255 neurons. All 138,639 neurons in the edge table are in it.
- 160 public skeletons for the morphology tests, split into 80 for calibration and 80 held out.

## Old IDs in a new release

The main result of this repository. It has its own page: [VERSION_DRIFT.md](VERSION_DRIFT.md).

## Query results against a reference

The queries were compared with a second implementation (`benchmarks/ground_truth/bio_reference.py`, plain pandas, no code from the package) on 16 real v783 circuits. All edges and weights agree. Two bad queries, one with a made-up ID and one asking for a filter the data does not have, are both refused.

This shows the query code does what its definition says. It does not show the definition is the best one for biology, and it is not a comparison with other software.

The benchmark also has a simple one-hop lookup in it (`2_one_hop_lookup`). It is a stand-in written for this repository. It has no ID check and no multi-hop support, so its lower score follows from how it was built.

> Correction, 28 December 2026: up to version 0.1.0 this lookup was called "fafbseg-style" and its score was reported next to ours. It never ran `fafbseg`, and the comparison was not fair to that package. The name and the claim are gone.

## Summing by cell type

`Tracer` keeps the `top_k` strongest pairs of the whole query, not of each neuron. With many seed neurons that hides pathways made of many small connections. For the 210 LPLC2 neurons (`min_synapses=5`, `top_k=25`), none of the 25 pairs kept goes to DNp01, although 189 LPLC2 neurons connect to it with 1,080 synapses in total.

This is a property of that setting, not of tracing neuron by neuron. Taking the top 25 partners of each neuron keeps 98 of those pairs and 839 of the synapses. The connection itself is well known (Klapoetke et al., 2017; Ache et al., 2019). `type-connectivity` avoids the problem by summing first and ranking after.

The totals are recounted by separate code after each run. A test breaks the counting code on purpose and checks that the recount notices.

## Morphology QC

- Unhealed skeletons (160): 50.0% of normal neurons are flagged as broken. Healing gaps up to 5 um with NAVis brings that to 0.0%, and also brings the detection of neurons annotated `outlier_seg` from 76.0% down to 0.0%. Healing hides real defects along with the false ones.
- Held-out set (80), without access to the annotators' label: single rules find 4% to 20% of the `outlier_seg` neurons. A logistic regression on 16 shape features finds 88% (22 of 25, 95% CI 70% to 96%) and wrongly flags 35% of the others. Good enough to order a review queue, not to decide anything.

## Reproducibility

- CI runs lint, type checks and the offline tests on every push.
- `scripts/verify_clean_repro.sh` does the same in a fresh environment built from `uv.lock`.
- A saved run can be replayed and gives the same edges. Changing any file in it is detected.

## Not tested

Live CAVE access, split and merge history from the ChunkedGraph, and any dataset other than FlyWire. The first two need a token, see [DATASET_ACCESS.md](DATASET_ACCESS.md).
