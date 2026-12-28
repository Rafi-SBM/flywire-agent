# What happens to old neuron IDs in a new FlyWire release

A list of FlyWire neuron IDs belongs to one release. Proofreading gives an edited neuron a new ID, so a list saved from release 630 is partly dead in release 783. Joining it to the new data does not fail. The missing neurons just drop out.

This page measures how much that matters.

![Synapses counted on v783 as a share of the v630 count, with old IDs and with mapped IDs](figures/version_drift.svg)

## Result

Out of 128,742 entries in the v630 annotation table, 21,957 (17.1%) have an ID that no longer exists in v783. Leaving out 764 objects the table itself labels `not_a_neuron`, it is 16.6%.

For the 28,354 type-to-type connections with at least 100 synapses in both releases:

| Compared with the v630 count | Old IDs on v783 | IDs mapped to v783 |
| :--- | ---: | ---: |
| Changed by more than 10% | 68.8% | 0.6% |
| Changed by more than 50% | 37.3% | 0.02% |
| Connection gone completely | 14.5% | 0% |
| Strongest downstream partner is a different type (4,437 types) | 30.2% | 0.7% |

So the wiring between cell types hardly changed between the two releases. Almost all of the change a script would report comes from the broken join.

The loss is bigger than 17% because edits are not spread evenly. Among typed neurons, 26% of the top tenth by output synapses had their ID changed, 21% of the top quarter, and 11% of the rest. That top quarter makes 75% of the synapses. Big neurons get proofread the most, so the IDs that break are the ones that matter most.

Four known pathways:

| Pathway | v630 | v783, old IDs | v783, mapped |
| :--- | ---: | ---: | ---: |
| LPLC2 to DNp01 | 1,090 | 892 | 1,080 |
| LC4 to DNp01 | 813 | 709 | 805 |
| EPG to PEN_a(PEN1) | 2,862 | 2,192 | 2,868 |
| ORN_DA1 to DA1_lPN | 5,554 | 5,443 | 5,556 |

At the level of cell types with two or more neurons (4,515): 2,599 keep every ID, 1,673 lose some, 243 lose all. The middle group is the dangerous one. It returns a normal-looking answer that is too small.

## Method

1. Take every neuron in the v630 annotation table with its root ID, supervoxel ID and type label.
2. Find the same supervoxel in the v783 table. Supervoxels do not change between releases, so this links the old root ID to the new one.
3. Add up synapses for each pair of types three ways: old IDs on v630 edges, old IDs on v783 edges, mapped IDs on v783 edges. The type labels are the v630 ones each time, so only the IDs differ.

82 rows that share an ID or a supervoxel with another row are left out. 871 stale IDs could not be mapped. 764 of those are the `not_a_neuron` objects, so 107 real neurons are missing.

## Checks

- The v783 edge file was compared with the official Zenodo release. All 15,091,983 neuron pairs have equal counts.
- 17,578 of the moved neurons have a nucleus ID in both tables. It matches for 17,576. The nucleus is not used for the mapping, so this is a separate test of it.
- No ID that is still valid maps to a different ID.
- All headline numbers were computed a second time with separate code (NumPy and SciPy, no shared functions) and came out the same.
- The result does not depend on the 100-synapse cut-off. At 50 and 500 the share of connections changed by more than 10% is 66.9% and 75.7%.

One of these checks caught a real mistake while this was being written. An early version of the script joined the tables as plain integers. Unmatched rows became `NaN`, the column turned into floats, and every 18-digit ID in it was rounded. The check on still-valid IDs reported 105,895 wrong ones.

## Limits

- One pair of releases of one brain. It says nothing about other datasets or about later releases.
- Only neurons that had a type label in v630 are in the connection totals: 45,675 of them. Only 12% of optic lobe neurons had a type at that point, so the optic lobe is underrepresented.
- "Old IDs" means no update at all. Tools that update IDs exist. `fafbseg.flywire.update_ids` does this through CAVE and also accepts supervoxels. The point here is the cost of skipping that step.
- Some connections in the 100-synapse group are pairs where one side has only one or two neurons. Losing one of them removes half or all of the count.
- Synapse counts are anatomy. They are not connection strength.

## Fix your own list

```bash
uv run flywire-agent remap old_annotations.tsv new_annotations.tsv --ids my_ids.txt -o mapped.csv
```

Every ID comes back as `unchanged`, `moved`, `not_found`, `ambiguous` or `unknown_id`. Nothing is guessed. If any ID could not be mapped the command exits with code 4. No CAVE token is needed.

## Run it again

| File | Source | Save as |
| :--- | :--- | :--- |
| Annotations, v630 | [flywire_annotations v1.1.0](https://github.com/flyconnectome/flywire_annotations/tree/v1.1.0/supplemental_files) `Supplemental_file1_annotations.tsv` | `data/flywire_v630/annotations_v1.1.0.tsv` |
| Annotations, v783 | [flywire_annotations v2.1.0](https://github.com/flyconnectome/flywire_annotations/tree/v2.1.0/supplemental_files) `Supplemental_file1_neuron_annotations.tsv` | `data/flywire_v783/` |
| Edges, v630 and v783 | [philshiu/Drosophila_brain_model](https://github.com/philshiu/Drosophila_brain_model) (Shiu et al., 2024) | `data/shiu_2024/connectivity_630.parquet`, `connectivity_783.parquet` |
| Edges, v783 (for the check) | [Zenodo 10676866](https://zenodo.org/records/10676866) `proofread_connections_783.feather` | `data/flywire_v783/` |

```bash
uv run python experiments/run_version_drift.py    # about 15 seconds
uv run python experiments/plot_version_drift.py
```

Results: [version_drift_630_783.json](../experiments/results/version_drift_630_783.json)
