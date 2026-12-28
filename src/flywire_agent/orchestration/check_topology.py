"""Typed wrapper tool for MorphologyQC."""

from __future__ import annotations

from typing import Any

from flywire_agent.datasets.base import ConnectomeAdapter
from flywire_agent.morphology.qc import MorphologyQC
from flywire_agent.schemas.common import SnapshotContext
from flywire_agent.schemas.plan import QCConfig
from flywire_agent.schemas.results import QCReport


def check_topology(
    adapter: ConnectomeAdapter,
    neurons: list[dict[str, Any]],
    qc_config: QCConfig,
    context: SnapshotContext,
) -> QCReport:
    """Run stratified morphological QC on participating neurons."""
    return MorphologyQC(adapter).assess_neurons(neurons, qc_config, context)
