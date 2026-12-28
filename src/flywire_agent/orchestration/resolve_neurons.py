"""Workflow step that resolves neuron IDs."""

from __future__ import annotations

from flywire_agent.datasets.base import ConnectomeAdapter
from flywire_agent.resolution.resolver import Resolver
from flywire_agent.schemas.common import SnapshotContext
from flywire_agent.schemas.plan import EntityQuerySpec, ResolutionPolicy
from flywire_agent.schemas.results import ResolutionReport


def resolve_neurons(
    adapter: ConnectomeAdapter,
    entities: EntityQuerySpec,
    context: SnapshotContext,
    policy: ResolutionPolicy,
) -> ResolutionReport:
    """Resolve neuron IDs for the requested release."""
    return Resolver(adapter).resolve(entities, context, policy)
