"""Errors owned by the APB2 parsed-result I/O boundary."""

from __future__ import annotations


class ResultIOError(ValueError):
    """A path or persisted result cannot satisfy the APB2 result-I/O contract.

    Raised for expected result-format failures: an unsupported suffix, or an invalid in-memory
    or persisted result. The message names the cause; the subclasses that carry it are
    APB2-internal. It is a ``ValueError``.

    Example:
        >>> from pathlib import Path
        >>> from apb2.api import ResultIOError, read_parsed_levels
        >>> try:
        ...     read_parsed_levels(Path("results.csv"))
        ... except ResultIOError as error:
        ...     print(error)
        unsupported result suffix '.csv'; expected one of ['.duckdb', '.h5ad', '.h5mu', '.parquet']
    """


class UnsupportedResultFormatError(ResultIOError):
    """A path suffix does not name one of APB2's result formats."""


class InvalidResultError(ResultIOError):
    """A result value or persisted result violates its declared format contract."""
