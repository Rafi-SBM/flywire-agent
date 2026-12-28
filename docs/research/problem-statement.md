# Problem Statement: Reliable, Reproducible Circuit Analysis Across Evolving Connectomes

**Project:** `flywire-agent` (Research Project 001)  
**First target:** *Drosophila melanogaster* female adult brain (FAFB / FlyWire)  
**Later targets:** BANC, FANC, MaleCNS, MICrONS

## 1. Background

High-throughput volume electron microscopy (EM) and automated machine-learning segmentation now produce synaptic-resolution wiring diagrams at whole-brain and cortical scale. The FlyWire adult *Drosophila* brain is the clearest example (v783: 139,255 proofread neurons and ~50 million chemical synapses; Dorkenwald et al., 2024; Schlegel et al., 2024), built on petascale infrastructure such as the Connectome Annotation Versioning Engine (CAVE; Matsliah et al., 2024 / Dorkenwald et al., 2025). A reference genome is static; a large EM connectome is not. It is a living, collaboratively proofread graph: the community keeps editing the underlying chunked segmentation graph (ChunkedGraph) with split and merge operations. Each edit invalidates the affected `root_id` values and changes the synapse assignments, cell-type memberships, and derived circuit graphs that depend on them.

## 2. Where current connectome workflows go wrong

When someone queries an evolving connectome or re-runs a published analysis later, four coupled failure modes put the result at risk.

1. **Identifier drift and silent mis-mapping (stale root IDs).**
   A 64-bit `root_id` (for example `720575940626745392`) is only valid against a specific ChunkedGraph timestamp or materialized snapshot (FlyWire `v630`, `v783`, or a later live state). A script that hardcodes root IDs without pinning a materialization version either crashes against CAVE with a timestamp/root mismatch, or, if it auto-updates by largest-overlap heuristics (the default L2-overlap choice during one-to-many splits), silently resolves to a fragment that no longer stands for the original cell. On top of that, 64-bit FlyWire IDs are larger than the IEEE-754 double-precision safe-integer limit (`2^53 - 1 = 9007199254740991`), so they round silently in JavaScript/JSON tools such as Neuroglancer unless they are serialized losslessly as strings.

2. **Silent snapshot substitution and ambiguous negative results.**
   In a typical API workflow, a query that returns zero synapses or zero partners is read as biological absence. But zero rows can also come from an expired `root_id`, an unavailable historical materialization, truncated pagination, a silent fallback to a newer snapshot, or a mis-specified neuropil or cleft-score filter. Without explicit completeness metadata and a way to disambiguate a true zero, false negatives slip into circuit models unnoticed.

3. **Morphological QC that is never coupled to the query.**
   Automated segmentations still contain false merges (fused neurites or glia), false splits (orphaned fragments), artificial truncations, and dark-cytosol artifacts (flagged in FlyWire annotations as `outlier_seg` and `outlier_bio`; Schlegel et al., 2024). A standard connectivity query pulls the edge table without asking whether the neurons involved have topological anomalies, disconnected skeleton components, or missing somata, which lets reconstruction artifacts flow straight into multi-hop pathway claims or connectome-constrained simulations.

4. **No reproducible provenance, and arbitrary LLM-generated code.**
   Ad hoc notebooks and unconstrained LLM coding assistants routinely mix coordinate spaces (4x4x40 nm FAFB voxels vs. nanometres vs. micrometres vs. JRC2018 template space), treat chemical synapse counts as physiological weights, drop query parameters and dependency state, or depend on mutable live endpoints with no canonical provenance manifest.

## 3. Scope

`flywire-agent` takes on these failure modes with an open-source, deterministic, read-only framework for circuit analysis, verification, and provenance, with an optional constrained, typed planning layer on top.

> [!NOTE]
> This is computational-neuroscience infrastructure for reliable circuit querying, morphological QC, and reproducible provenance. It is **not** consciousness simulation, mind uploading, or digital immortality.
