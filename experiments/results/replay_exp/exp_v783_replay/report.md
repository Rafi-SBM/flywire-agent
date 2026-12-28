# Circuit Analysis Report — `run_20261221T100649Z_a6d4ca74`

- **Data Provenance:** SYNTHETIC TEST FIXTURE (Not biological FlyWire observations)
- **Question:** Replay vs migration on LC4
- **Snapshot:** `v783` (`flywire_fafb_production`)
- **Verification Status:** **SUCCESS**
- **Resolution Policy:** `fail_closed`
- **Execution Mode:** Replay

## 1. Entity Resolution (the resolver)

| Original Input | Status | Resolved Root ID | Confidence | Cell Type | Note |
| :--- | :--- | :--- | :---: | :--- | :--- |
| `720575940990000001` | `unchanged` | `720575940990000001` | 1.00 | LC4 |  |

## 2. Circuit Connectivity (the tracer)

> [!NOTE]
> Edge weights below represent anatomical chemical **synapse counts** (`synapse_count`) and predicted neurotransmitter identities—never measured physiological synaptic conductances or causal necessity.

- **Seed Root IDs:** `720575940990000001`
- **Nodes:** 3 | **Edges:** 2 | **Pagination Complete:** True

| Hop | Pre Root ID | Post Root ID | Synapses | Predicted NT | Neuropils |
| :---: | :--- | :--- | :---: | :--- | :--- |
| 1 | `720575940990000001` | `720575940990000003` | 48 | acetylcholine | PLP_L:48 |
| 1 | `720575940990000001` | `720575940990000004` | 14 | acetylcholine | GNG:14 |

## 3. Morphological Quality Control (morphology QC)

| Root ID | Cell Type | QC Status | Cable (um) | Components | Soma | Anomalies |
| :--- | :--- | :--- | :---: | :---: | :---: | :--- |
| `720575940990000001` | LC4 | `passed` | 218.9 | 1 | True | None |
| `720575940990000003` | DNp01 | `passed` | 474.5 | 1 | True | None |
| `720575940990000004` | GNG_IN_syn | `passed` | 240.8 | 1 | True | None |

## 4. Independent Verification (the verifier)

- **[PASS] `dataset_selection_and_capability`:** Dataset fafb_flywire (synthetic_fixture) supported.
- **[PASS] `snapshot_context_consistency`:** Snapshot context consistently bound to v783.
- **[PASS] `segment_id_validity`:** All segment IDs are valid positive 64-bit integers.
- **[PASS] `resolution_provenance_and_ambiguity`:** Resolved 1 entities cleanly.
- **[PASS] `graph_filter_and_aggregation_integrity`:** Graph topology, filters, and synapse aggregation sums verified.
- **[PASS] `query_completeness_and_pagination`:** Query pagination complete.
- **[PASS] `morphological_qc_consistency`:** QC assessed 3 neurons with 0 structural issues.
- **[PASS] `visualization_coordinate_consistency`:** Neuroglancer scene coordinates and lossless segment IDs verified.
- **[PASS] `manifest_plan_hash_consistency`:** Manifest plan SHA-256 matches canonical execution plan.
