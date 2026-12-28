# Dataset Registry and Verified Metadata

This document separates what has been verified about each dataset from what is planned but unsupported, and records the exact storage, licensing, and authentication constraints.

## 1. Dataset modes

1. **Static published releases (`static_release`):** Immutable, checksummed bulk files downloaded locally (for example FlyWire `v783` from Zenodo plus `flywire_annotations`).
2. **Versioned snapshots (`historical_snapshot`):** Specific integer materialization versions queried through CAVE at fixed timestamps, subject to server retention.
3. **Live CAVE (`live_cave`):** Authenticated queries against the `flywire_fafb_production` ChunkedGraph and Materialization services.
4. **Synthetic fixtures (`synthetic_fixture`):** Deterministic offline graphs that look biological, with a controlled split/merge history and synthetic morphological perturbations, used for unit, regression, and ablation tests.

## 2. The verified first target: FAFB / FlyWire (`fafb_flywire`)

| Property | Verified Value / Status |
| :--- | :--- |
| **Species & Region** | *Drosophila melanogaster* adult female whole brain (FAFB) |
| **Primary Public Reference Release** | `v783` (139,255 proofread neurons; ~50M chemical synapses; Dorkenwald et al., *Nature* 2024) |
| **CAVE Datastack Name** | `flywire_fafb_production` (verified via `fafbseg` / CAVE documentation) |
| **Authentication (Live CAVE)** | Required. Google-linked CAVE token stored at `~/.cloudvolume/secrets/cave-secret.json` or `CAVE_TOKEN` / `FLYWIRE_API_TOKEN` |
| **Authentication (Static `v783`)** | Not required for GitHub `flyconnectome/flywire_annotations` or Zenodo records `10676866` and `10877326`. Codex web downloads (`codex.flywire.ai`) currently redirect to Google sign-in |
| **License & Terms** | Zenodo `10676866` & `10877326`: **CC BY 4.0** (verified via Zenodo API). FlyWire Codex exports: **CC BY-NC 4.0** |
| **Annotation Schema (`Supplemental_file1_neuron_annotations.tsv`)** | Pinned to **`flyconnectome/flywire_annotations@v2.1.0` (`ebd66db2596f`)** (27 columns verified locally across 139,255 rows: `supervoxel_id`, `root_id`, `pos_x/y/z`, `soma_x/y/z`, `nucleus_id`, `flow`, `super_class`, `cell_class`, `cell_sub_class`, `cell_type`, `hemibrain_type`, `ito_lee_hemilineage`, `hartenstein_hemilineage`, `morphology_group`, `top_nt`, `top_nt_conf`, `known_nt`, `known_nt_source`, `side`, `nerve`, `vfb_id`, `fbbt_id`, `status` [`outlier_seg`: 344, `outlier_bio`: 312]). Note: later `main`/`v3.x` releases modified `cell_type` vs `hemibrain_type` placements and added MaleCNS columns. |
| **Public GCS Precomputed Skeletons (`flywire_v141_m783`)** | Accessible without credentials via `https://storage.googleapis.com/flywire_v141_m783` (`skeletons_mip_1`, coordinates in `nm`; unhealed multi-component mesh skeletons). 40-neuron verified subset cached locally in `data/flywire_v783/skeletons/`. |
| **Coordinate Resolution** | FAFB14.1 EM voxel space: **4 x 4 x 40 nm** (`pos_x/y/z`, `soma_x/y/z` in `Supplemental_file1` are 4x4x40 nm voxels; GCS `skeletons_mip_1` coordinates are in `nm`). |
| **Static Bulk Download Sizes & Checksums (Zenodo)** | `10676866`: `proofread_connections_783.feather` (852,022,274 B, `md5:f48f972d262323a102aed49af1396b8a`), `flywire_synapses_783.feather` (9,492,998,242 B, `md5:f8f1b97c9d4b0ea9b4c8b287f6b99091`), `per_neuron_neuropil_count_post_783.feather` (233,843,050 B, `md5:bb5999f10920ade803d9f37097a43a56`), `per_neuron_neuropil_count_pre_783.feather` (16,853,770 B, `md5:90fcdb42c1ba05ed92820840fa1e6ba0`), `proofread_root_ids_783.npy` (1,114,168 B, `md5:e0e6c19732fd8c7a4e39a2d170105421`). `10877326`: `sk_lod1_783_healed_ds2.parquet` (5,355,543,468 B, `md5:a4c104776f33ec539ef859064c4de3df`). |
| **Historical Materializations** | Server retention of older CAVE materializations (e.g., `v630`) cannot be assumed indefinitely without local archive or authenticated `client.materialize.get_versions()` check |

## 3. Planned datasets (registered but unsupported)

These are rejected at runtime rather than stubbed out or mixed in with FAFB IDs:

| Dataset ID | Organism / Scope | Primary Infrastructure | Status in `flywire-agent` |
| :--- | :--- | :--- | :--- |
| `banc` | *Drosophila* Brain and Nerve Cord | CAVE (`brain_and_nerve_cord`, `brain_and_nerve_cord_public`) / neuPrint | Planned (Unsupported) |
| `fanc` | *Drosophila* Female Adult Nerve Cord | CAVE | Planned (Unsupported) |
| `malecns` | *Drosophila* Male Central Nervous System | neuPrint (`male-cns:v1.0`) | Planned (Unsupported) |
| `microns` | Mouse visual cortex (~1 mm^3) | CAVE (`minnie65_public`) | Planned (Unsupported) |
