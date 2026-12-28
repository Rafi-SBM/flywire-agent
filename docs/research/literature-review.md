# Literature Review: Evolving Connectomes, Proofreading Dynamics, Morphology QC, and Circuit Modeling

## 1. Whole-brain *Drosophila* connectomics (FAFB and FlyWire)

The foundational serial-section transmission electron microscopy (ssTEM) volume of the Female Adult Fly Brain (FAFB) was acquired by Zheng et al. (2018) at 4 x 4 x 40 nm voxel resolution. Automated flood-filling/affinity-based segmentation and distributed community proofreading via FlyWire produced the first complete adult insect whole-brain connectome, released publicly at materialization snapshot `v783` (Dorkenwald et al., 2024). The `v783` release encompasses 139,255 proofread neurons and approximately 50 million chemical synapses across both hemispheres and optic lobes.

Two companion efforts define the biological annotation and chemical-sign layer essential for circuit analysis:
- **Hierarchical cell typing (Schlegel et al., 2024):** Provided a consensus hierarchical classification (`flow`, `super_class`, `cell_class`, `cell_sub_class`, `supertype`, `cell_type`, `hemibrain_type`, developmental hemilineages) and cross-connectome matching to the Janelia hemibrain (`v1.2.1`), maintained publicly in `flyconnectome/flywire_annotations`. Importantly, the annotation schema explicitly documents reconstruction anomalies via `status` labels (`outlier_seg` for segmentation issues such as dark cytosol; `outlier_bio` for biological/homologue structural differences).
- **Neurotransmitter prediction (Eckstein et al., 2024):** Trained convolutional classifiers directly on EM synaptic cleft imagery to predict probabilities over six transmitters (`acetylcholine`, `gaba`, `glutamate`, `dopamine`, `serotonin`, `octopamine`), enabling polarity-aware circuit analysis while retaining prediction uncertainty (`top_nt_conf`).

## 2. Versioning infrastructure: CAVE and the ChunkedGraph

Petascale EM connectomics has to support many people editing at once while still giving reproducible snapshots. The Connectome Annotation Versioning Engine (CAVE; Dorkenwald et al., 2025, *Nature Methods*) does this with two coupled parts:
- **ChunkedGraph:** Stores supervoxels as immutable atomic leaves in an octree-like agglomeration graph, where proofreading splits and merges create new `root_id` nodes at exact UTC edit timestamps while preserving complete ancestor-successor lineage edges.
- **Materialization Service:** Periodically freezes segmentation IDs against spatial annotation tables (synapses, nuclei, cell types) into numbered integer snapshots (e.g., FlyWire `v630`, `v783`). However, CAVE servers do not guarantee indefinite retention of every historical materialization version, and querying an annotation snapshot with a `root_id` created after or invalidated before that snapshot's timestamp raises version-incompatibility errors unless explicit lineage reconciliation is performed.

## 3. Existing programmatic tools (Natverse, NAVis, fafbseg-py, Coda, Codex)

- **Natverse (Bates et al., 2020):** An R ecosystem built around `nat`, providing neuron manipulation, NBLAST morphological similarity, bridging registrations (`nat.flybrains`), and connectome queries (`fafbseg` in R).
- **NAVis and flybrains (Schlegel et al.):** The Python counterpart to Natverse, offering fast skeleton/mesh/dotprop representations (`navis`, accelerated by `navis-fastcore`), Strahler order pruning, morphometrics, axon-dendrite splitting, and template registrations (`navis-flybrains`).
- **fafbseg-py:** Python bindings for FlyWire/FAFB built atop `CAVEclient` and `navis`, providing `update_ids`, `get_lineage_graph`, `is_latest_root`, `find_common_time`, `synapses.get_synapses`, and `get_skeletons`. Crucially, in `fafbseg.flywire.update_ids`, when a neuron undergoes a one-to-many split and multiple candidate roots exist, the default heuristic computes Level-2 (L2) ID overlap and selects the candidate with the largest L2 overlap, returning a confidence score rather than failing closed.
- **FlyWire Codex (codex.flywire.ai):** Princeton's web explorer for static `v783` queries, pathway search, and curated CSV bulk downloads (distributed under CC BY-NC 4.0; bulk static connectivity/skeleton archives are also hosted on Zenodo records `10676866` and `10877326` under CC BY 4.0). Codex intentionally restricts unauthenticated live bulk scraping and requires interactive login for web queries.
- **Coda (coda.science; `navis-org/coda`):** A browser-based visual node editor supporting CAVE, neuPrint, CATMAID, and local data, offering NBLAST, shortest paths, Neuroglancer URL export, Python/R code export, an AI workflow assistant, and an MCP server.

## 4. Related connectomes beyond FAFB/FlyWire

Comparative work across connectomes spans several organisms and infrastructures:
- **BANC (Brain and Nerve Cord; Bates et al., 2026, *Nature*):** Unites adult female *Drosophila* brain and ventral nerve cord (~160,000+ neurons, ~40M synapses) on CAVE (`brain_and_nerve_cord`, `brain_and_nerve_cord_public`) with neuPrint mirrors.
- **FANC (Female Adult Nerve Cord; Phelps et al., 2021, *Cell*):** CAVE-backed connectome of the adult female *Drosophila* ventral nerve cord.
- **MaleCNS (Berg et al., 2026, *Cell*):** Janelia FlyEM male *Drosophila* central nervous system (`male-cns:v1.0`), primarily hosted via neuPrint rather than CAVE.
- **MICrONS (MICrONS Consortium, 2025, *Nature*):** Petascale ~1 mm^3 mouse visual cortex EM reconstruction paired with two-photon calcium imaging, hosted on CAVE (`minnie65_public`).
- **OpenWorm (Szigeti et al., 2014):** Open-science project modeling *C. elegans* (~302 neurons) using curated wiring diagrams (White et al., Cook et al.) and specialized simulation/neuroinformatics toolboxes rather than CAVE.

## 5. Automated morphological QC and connectome-constrained simulation

Two lines of work are the reason to couple morphological QC tightly to circuit extraction:
- **Segmentation-error detection and mesh decomposition:** **NEURD** (Celii et al., 2025, *Nature*) decomposes 3D neuronal meshes from MICrONS into annotated axon/dendrite graphs to detect and prune false merges using local geometry and compartment heuristics, alongside ML/multimodal approaches (e.g., 3D CNN error detectors and ConnectomeBench). In *Drosophila* skeleton analysis, morphometrics such as cable length, Strahler order, connected component count, and soma presence (via `navis`) provide lightweight indicators of fragmentation, truncation, or merge anomalies, provided thresholds account for cell-type scale variation (e.g., Kenyon cells vs. wide-field tangential or descending neurons).
- **Connectome-constrained circuit modelling:** Recent whole-brain and visual-system simulations—including leaky integrate-and-fire models of the FlyWire brain (Shiu et al., 2024, *Nature*) and task-optimized connectome-constrained recurrent networks across the optic lobe (Lappalainen et al., 2024, *Nature*)—demonstrate that circuit models depend critically on exact structural edge sets and predicted neurotransmitter signs (`EC` vs. `IN`). However, these models inherit upstream segmentation errors, missing annotations, and snapshot-specific `root_id` shifts unless input circuits are version-pinned, morphologically audited, and verified.
- **Emerging LLM/AI workflows:** Exploratory projects (e.g., Thompson et al., 2025 using LLM priors for mammalian tractography; Coda's natural-language node generator; `llm-connectome-editing` prototypes) show growing interest in AI-assisted connectomics, but highlight the danger of unconstrained code generation, hallucinated identifiers, and unverified biological claims.
