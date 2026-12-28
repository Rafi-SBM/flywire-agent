"""Dataset-specific typed exceptions for fail-closed error handling."""


class FlywireAgentDatasetError(RuntimeError):
    """Base error for connectome dataset access and validation."""


class UnsupportedDatasetError(FlywireAgentDatasetError):
    """Raised when requesting an unimplemented or unrecognized dataset."""


class AuthenticationRequiredError(FlywireAgentDatasetError):
    """Raised when live CAVE/API access is requested without valid credentials."""


class SnapshotUnavailableError(FlywireAgentDatasetError):
    """Raised when a requested historical materialization snapshot is unavailable."""


class PaginationIncompleteError(FlywireAgentDatasetError):
    """Raised when a bounded query hits truncation without complete pagination."""


class RateLimitExceededError(FlywireAgentDatasetError):
    """Raised when external API rate limiting cannot be satisfied within retry budget."""


class QueryBoundsExceededError(FlywireAgentDatasetError):
    """Raised when a query violates configured row/node/timeout safety bounds."""


class SchemaValidationError(FlywireAgentDatasetError):
    """Raised when retrieved static or live tables fail expected schema validation."""
