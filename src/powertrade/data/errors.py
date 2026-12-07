"""Exceptions raised by the data layer."""

from __future__ import annotations


class DataError(Exception):
    """Base class for data-layer errors."""


class SourceUnavailableError(DataError):
    """A remote source could not be reached or kept failing after retries."""


class SourceResponseError(DataError):
    """A source answered, but the payload was not in the documented shape."""


class CacheMissError(DataError):
    """Offline mode was requested and the needed raw data is not cached."""


class CredentialsMissingError(DataError):
    """API credentials are required but were not provided."""


class DataValidationError(DataError):
    """A dataset failed a blocking validation check."""
