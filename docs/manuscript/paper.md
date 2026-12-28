# Old neuron IDs, not proofreading, explain most apparent wiring change between two FlyWire releases

Shaik Balaji Mahammad Rafi

Working draft 0.4, 28 December 2026. Not peer reviewed. Code and results: [github.com/Rafi-SBM/flywire-agent](https://github.com/Rafi-SBM/flywire-agent)

## Abstract

Neurons in the FlyWire connectome are identified by root IDs, and a root ID changes whenever its neuron is edited. IDs saved from one release are therefore partly invalid in the next. A join against the new release does not report this. It returns fewer rows. I measured the effect between two public releases, 630 and 783. Of 128,742 annotated entries, 17.1% had an ID that no longer exists. For 28,354 connections between cell types with at least 100 synapses in both releases, using the old IDs made 68.8% differ from their v630 count by more than 10%, and 14.5% disappear. After mapping the IDs through their anchor supervoxels, 0.6% differed by more than 10% and none disappeared. The strongest downstream partner type changed for 30.2% of types with old IDs and for 0.7% with mapped IDs. Wiring between cell types was almost the same in both releases. Nearly all of the change that a naive re-run reports is an identifier error. I also describe a small tool that maps ID lists between releases without authenticated access.

## 1. Introduction

Large electron microscopy connectomes are edited after they are published. FlyWire, the connectome of an adult female *Drosophila* brain, has two widely used public releases, materialization 630 (2023) and 783 (2024) [1, 2]. CAVE, the system behind it, gives every edited neuron a new root ID and keeps the history of edits [3]. Its documentation and the `fafbseg` package tell users to update IDs, and `fafbseg.flywire.update_ids` does it.

Many analyses still start from a file of IDs. If that file is one release old, each stale ID fails to match and its row is dropped. The result looks normal. The question here is how large the resulting error is, and whether it can be told apart from real change in the reconstruction.

Related work asks a different question. Yad and Nabila [4] compare nine reconstructions of the fly head-direction circuit and show that reconstruction choices change the behaviour of network models built on them. That is about real differences between wiring diagrams. This note is about an error that appears when the wiring is the same. I did not find a published measurement of it for these two releases, but my search was not exhaustive.

## 2. Data and method

Annotations: `flywire_annotations` v1.1.0 (root IDs at 630) and v2.1.0 (root IDs at 783) [2]. Edges: neuron-to-neuron synapse counts for 630 and 783 distributed with Shiu et al. [5].

Each annotated neuron has an anchor point and the ID of the supervoxel under it. Supervoxels are fixed, so a supervoxel that appears in both tables links the old root ID to the new one. An ID that is still valid maps to itself. 82 rows sharing an ID or supervoxel with another row were left out.

Neurons were labelled with their v630 cell type, or hemibrain type if no cell type was given. 45,675 neurons had a label. Synapses were summed for each ordered pair of types in three ways: old IDs on v630 edges, old IDs on v783 edges, mapped IDs on v783 edges. The labels were the same each time.

## 3. Results

21,957 IDs (17.1%) were stale. Without 764 objects labelled `not_a_neuron`, the share is 16.6%. The mapping recovered 21,086 of them (96.0%).

Table 1. Change since v630 seen in a re-run on v783, for 28,354 type-to-type connections.

| | Old IDs | Mapped IDs |
| :--- | ---: | ---: |
| Median synapse count, share of v630 | 0.62 | 1.00 |
| Changed by more than 10% | 68.8% | 0.6% |
| Changed by more than 50% | 37.3% | 0.02% |
| Gone | 14.5% | 0% |
| Strongest partner type differs (4,437 types) | 30.2% | 0.7% |

![Figure 1](../figures/version_drift.svg)

Figure 1. Synapses counted on v783 as a share of the v630 count.

The error is larger than the share of stale IDs because edits follow size. Among typed neurons, 26% of the top tenth by output synapses had a new ID, 21% of the top quarter, and 11% of the rest. The top quarter makes 75% of the output synapses.

Of 4,515 types with at least two neurons, 2,599 kept all IDs, 243 lost all, and 1,673 lost some. Only the 243 give an empty result that a user might notice.

## 4. Checks

The v783 edges were compared with the official release on Zenodo [6]: all 15,091,983 pairs are equal. Nucleus IDs were not used for the mapping. They are present in both tables for 17,578 of the moved neurons and agree for 17,576. The totals were computed a second time with separate code and agreed. With thresholds of 50 and 500 synapses instead of 100, old IDs changed 66.9% and 75.7% of connections by more than 10%.

## 5. Discussion

Someone who re-runs an old analysis on v783 with old IDs would conclude that the connectome was rewired. It was not. For type-level questions, results from v630 mostly carry over to v783 once the IDs are mapped.

Three cheap habits prevent the error. Store the release number next to every list of IDs. Store the supervoxel ID as well, because it survives edits. Count how many IDs matched before using the result, and stop if some did not.

A second problem appeared during this work. Root IDs have 18 digits and do not fit in a double. A left join in pandas turned an integer column into floats and rounded 105,895 IDs without a warning. A check that valid IDs map to themselves caught it.

## 6. Limitations

This covers two releases of one brain. Only labelled neurons enter the connection totals, and only 12% of optic lobe neurons had a label in v630. The mapping finds the neuron at the anchor point and cannot say whether an edit was a split or a merge. Types with one or two neurons lose half or all of their count when one ID breaks. Synapse counts describe anatomy and not function.

## 7. The tool

`flywire-agent remap` maps a list of IDs between two public annotation tables and marks each one as unchanged, moved, not found, ambiguous or unknown. It never chooses between candidates. It covers less than CAVE, and it works without an account. The rest of the package is described in the [repository](../../README.md), and its own tests in [VALIDATION.md](../VALIDATION.md).

## References

1. Dorkenwald S, et al. Neuronal wiring diagram of an adult brain. *Nature* 634, 124-138 (2024). [doi:10.1038/s41586-024-07558-y](https://doi.org/10.1038/s41586-024-07558-y)
2. Schlegel P, et al. Whole-brain annotation and multi-connectome cell typing of *Drosophila*. *Nature* 634, 139-152 (2024). [doi:10.1038/s41586-024-07686-5](https://doi.org/10.1038/s41586-024-07686-5)
3. Dorkenwald S, et al. CAVE: Connectome Annotation Versioning Engine. *Nature Methods* 22, 1112-1120 (2025). [doi:10.1038/s41592-024-02426-z](https://doi.org/10.1038/s41592-024-02426-z)
4. Yad MAA, Nabila NT. Predictable drift and limits of stability prediction in connectome-constrained models of the fly compass. arXiv:2610.29205 (2026). [arxiv.org/abs/2610.29205](https://arxiv.org/abs/2610.29205)
5. Shiu PK, et al. A *Drosophila* computational brain model reveals sensorimotor processing. *Nature* 634, 210-219 (2024). [doi:10.1038/s41586-024-07763-9](https://doi.org/10.1038/s41586-024-07763-9)
6. FlyWire Consortium. FlyWire whole-brain connectome connectivity data, version 783. Zenodo (2024). [doi:10.5281/zenodo.10676866](https://doi.org/10.5281/zenodo.10676866)
