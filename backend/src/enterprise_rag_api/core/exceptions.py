"""Application-level errors mapped to HTTP responses at the API boundary."""


class NotFoundError(Exception):
    """A tenant-scoped resource does not exist."""


class ConflictError(Exception):
    """A requested state transition is not valid."""
