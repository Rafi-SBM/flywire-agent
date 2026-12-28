"""Dataset adapters and capability registry."""

from flywire_agent.datasets.base import (
    ConnectomeAdapter,
    LineageLookupResult,
    SkeletonData,
    SnapshotInfo,
    create_adapter,
)
from flywire_agent.datasets.errors import (
    AuthenticationRequiredError,
    FlywireAgentDatasetError,
    PaginationIncompleteError,
    QueryBoundsExceededError,
    RateLimitExceededError,
    SchemaValidationError,
    SnapshotUnavailableError,
    UnsupportedDatasetError,
)
from flywire_agent.datasets.registry import (
    DATASET_REGISTRY,
    DatasetCapability,
    assert_dataset_supported,
    get_dataset_capability,
    list_dataset_capabilities,
)

__all__ = [
    "DATASET_REGISTRY",
    "AuthenticationRequiredError",
    "ConnectomeAdapter",
    "DatasetCapability",
    "FlywireAgentDatasetError",
    "LineageLookupResult",
    "PaginationIncompleteError",
    "QueryBoundsExceededError",
    "RateLimitExceededError",
    "SchemaValidationError",
    "SkeletonData",
    "SnapshotInfo",
    "SnapshotUnavailableError",
    "UnsupportedDatasetError",
    "assert_dataset_supported",
    "create_adapter",
    "get_dataset_capability",
    "list_dataset_capabilities",
]
