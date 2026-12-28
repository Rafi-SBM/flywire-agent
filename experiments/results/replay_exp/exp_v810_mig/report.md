# Circuit Analysis Report — `run_20261221T100650Z_33d21eaf`

- **Data Provenance:** SYNTHETIC TEST FIXTURE (Not biological FlyWire observations)
- **Question:** Replay vs migration on LC4
- **Snapshot:** `v810` (`flywire_fafb_production`)
- **Verification Status:** **SUCCESS**
- **Resolution Policy:** `fail_closed`
- **Execution Mode:** Migration

## 1. Entity Resolution (the resolver)

| Original Input | Status | Resolved Root ID | Confidence | Cell Type | Note |
| :--- | :--- | :--- | :---: | :--- | :--- |
| `720575940990000001` | `many_to_one_merge` | `720575940990810001` | 1.00 | LC4 |  |

## 2. Circuit Connectivity (the tracer)

> [!NOTE]
> Edge weights below represent anatomical chemical **synapse counts** (`synapse_count`) and predicted neurotransmitter identities—never measured physiological synaptic conductances or causal necessity.

- **Seed Root IDs:** `720575940990810001`
- **Nodes:** 1 | **Edges:** 0 | **Pagination Complete:** True
- **Empty Result Reason:** `no_edges_matched_filters_or_zero_connectivity_in_snapshot`

## 3. Morphological Quality Control (morphology QC)

| Root ID | Cell Type | QC Status | Cable (um) | Components | Soma | Anomalies |
| :--- | :--- | :--- | :---: | :---: | :---: | :--- |
| `720575940990810001` | LC4 | `insufficient_information` | 0.0 | 0 | False | skeleton_unavailable |

## 4. Independent Verification (the verifier)

- **Negative Result Disambiguation:** `genuine_zero_connectivity_under_active_filters`
- **[PASS] `dataset_selection_and_capability`:** Dataset fafb_flywire (synthetic_fixture) supported.
- **[PASS] `snapshot_context_consistency`:** Snapshot context consistently bound to v810.
- **[PASS] `segment_id_validity`:** All segment IDs are valid positive 64-bit integers.
- **[PASS] `resolution_provenance_and_ambiguity`:** Resolved 1 entities cleanly.
- **[PASS] `graph_filter_and_aggregation_integrity`:** Graph topology, filters, and synapse aggregation sums verified.
- **[PASS] `query_completeness_and_pagination`:** Query pagination complete.
- **[PASS] `morphological_qc_consistency`:** QC assessed 1 neurons with 0 structural issues.
- **[PASS] `visualization_coordinate_consistency`:** Neuroglancer scene coordinates and lossless segment IDs verified.
- **[PASS] `manifest_plan_hash_consistency`:** Manifest plan SHA-256 matches canonical execution plan.
