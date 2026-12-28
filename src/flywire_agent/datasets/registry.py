"""Dataset capability registry preventing unsupported queries and cross-dataset ID mixing."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from flywire_agent.datasets.errors import UnsupportedDatasetError
from flywire_agent.schemas.common import CoordinateMetadata, CoordinateSpace, DatasetId, DatasetMode


class DatasetCapability(BaseModel):
    """Explicit registry entry documenting verified capabilities of a connectome dataset."""

    model_config = ConfigDict(extra="forbid")

    dataset: DatasetId
    display_name: str
    species: str
    region: str
    supported: bool
    unsupported_reason: str | None = None
    datastacks: list[str] = Field(default_factory=list)
    supported_modes: list[DatasetMode] = Field(default_factory=list)
    reference_releases: list[str] = Field(default_factory=list)
    requires_auth_for_live: bool = True
    license_notes: str
    coordinate_metadata: CoordinateMetadata
    supports_synapses: bool = False
    supports_neurotransmitters: bool = False
    supports_cleft_scores: bool = False
    supports_skeletons: bool = False
    supports_lineage: bool = False
    supports_proofreading_metadata: bool = False
    annotation_tables: list[str] = Field(default_factory=list)
    synapse_tables: list[str] = Field(default_factory=list)


DATASET_REGISTRY: dict[DatasetId, DatasetCapability] = {
    DatasetId.FAFB_FLYWIRE: DatasetCapability(
        dataset=DatasetId.FAFB_FLYWIRE,
        display_name="FAFB / FlyWire Adult Drosophila Whole Brain",
        species="Drosophila melanogaster (female adult)",
        region="Whole brain (central brain + bilateral optic lobes)",
        supported=True,
        datastacks=["flywire_fafb_production"],
        supported_modes=[
            DatasetMode.STATIC_RELEASE,
            DatasetMode.HISTORICAL_SNAPSHOT,
            DatasetMode.LIVE_CAVE,
            DatasetMode.SYNTHETIC_FIXTURE,
        ],
        reference_releases=["v783", "v630"],
        requires_auth_for_live=True,
        license_notes=(
            "Zenodo v783 connectivity/skeletons (10676866, 10877326): CC BY 4.0; "
            "FlyWire Codex exports: CC BY-NC 4.0."
        ),
        coordinate_metadata=CoordinateMetadata(
            space=CoordinateSpace.FAFB14_1_VOXEL_4X4X40NM,
            units="voxel_4x4x40nm",
            voxel_size_nm=(4.0, 4.0, 40.0),
            template_space="FAFB14.1",
        ),
        supports_synapses=True,
        supports_neurotransmitters=True,
        supports_cleft_scores=True,
        supports_skeletons=True,
        supports_lineage=True,
        supports_proofreading_metadata=True,
        annotation_tables=[
            "Supplemental_file1_neuron_annotations.tsv",
            "neuron_information_v2",
        ],
        synapse_tables=["synapses_nt_v1", "proofread_connections_783.feather"],
    ),
    DatasetId.BANC: DatasetCapability(
        dataset=DatasetId.BANC,
        display_name="BANC (Brain and Nerve Cord)",
        species="Drosophila melanogaster (female adult)",
        region="Brain + Ventral Nerve Cord",
        supported=False,
        unsupported_reason="Future expansion target; not implemented in v0.1.",
        datastacks=["brain_and_nerve_cord", "brain_and_nerve_cord_public"],
        supported_modes=[],
        requires_auth_for_live=True,
        license_notes="See BANC consortium data release terms (Bates et al., Nature 2026).",
        coordinate_metadata=CoordinateMetadata(
            space=CoordinateSpace.FAFB14_1_NM,
            units="nm",
            voxel_size_nm=None,
            template_space="BANC",
        ),
    ),
    DatasetId.FANC: DatasetCapability(
        dataset=DatasetId.FANC,
        display_name="FANC (Female Adult Nerve Cord)",
        species="Drosophila melanogaster (female adult)",
        region="Ventral Nerve Cord",
        supported=False,
        unsupported_reason="Future expansion target; not implemented in v0.1.",
        datastacks=["fanc_production_mar2021"],
        supported_modes=[],
        requires_auth_for_live=True,
        license_notes="See FANC consortium terms (Phelps et al., Cell 2021).",
        coordinate_metadata=CoordinateMetadata(
            space=CoordinateSpace.FAFB14_1_NM,
            units="nm",
            voxel_size_nm=None,
            template_space="FANC",
        ),
    ),
    DatasetId.MALECNS: DatasetCapability(
        dataset=DatasetId.MALECNS,
        display_name="Janelia MaleCNS",
        species="Drosophila melanogaster (male adult)",
        region="Male Central Nervous System",
        supported=False,
        unsupported_reason="Future expansion target (neuPrint backend); not implemented in v0.1.",
        datastacks=["male-cns:v1.0"],
        supported_modes=[],
        requires_auth_for_live=True,
        license_notes="See Janelia FlyEM MaleCNS release terms (Berg et al., Cell 2026).",
        coordinate_metadata=CoordinateMetadata(
            space=CoordinateSpace.FAFB14_1_NM,
            units="nm",
            voxel_size_nm=None,
            template_space="MaleCNS",
        ),
    ),
    DatasetId.MICRONS: DatasetCapability(
        dataset=DatasetId.MICRONS,
        display_name="MICrONS Mouse Visual Cortex (Minnie65)",
        species="Mus musculus",
        region="~1 mm^3 Visual Cortex",
        supported=False,
        unsupported_reason="Future expansion target; not implemented in v0.1.",
        datastacks=["minnie65_public"],
        supported_modes=[],
        requires_auth_for_live=True,
        license_notes="See MICrONS Explorer terms (MICrONS Consortium, Nature 2025).",
        coordinate_metadata=CoordinateMetadata(
            space=CoordinateSpace.FAFB14_1_NM,
            units="nm",
            voxel_size_nm=None,
            template_space="Minnie65",
        ),
    ),
}


def list_dataset_capabilities() -> list[DatasetCapability]:
    """Return all registered dataset capabilities in deterministic order."""
    return [DATASET_REGISTRY[ds] for ds in DatasetId]


def get_dataset_capability(dataset: DatasetId) -> DatasetCapability:
    """Return capability entry or raise UnsupportedDatasetError."""
    cap = DATASET_REGISTRY.get(dataset)
    if cap is None:
        raise UnsupportedDatasetError(f"Unknown dataset: {dataset}")
    return cap


def assert_dataset_supported(dataset: DatasetId, mode: DatasetMode) -> DatasetCapability:
    """Fail closed if a dataset or mode is unsupported."""
    cap = get_dataset_capability(dataset)
    if not cap.supported:
        raise UnsupportedDatasetError(
            f"Dataset '{dataset.value}' is not supported yet: {cap.unsupported_reason}"
        )
    if mode not in cap.supported_modes:
        raise UnsupportedDatasetError(
            f"Mode '{mode.value}' is not supported for dataset '{dataset.value}'."
        )
    return cap
