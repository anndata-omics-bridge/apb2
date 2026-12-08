"""The one error type every expected conversion failure belongs to."""

from __future__ import annotations


class ConversionError(ValueError):
    """Vendor files cannot be converted as requested: the input, its rules or its values.

    Building a ``ParseRuleCompiler`` and parsing raise it, or a subclass, for expected
    failures: a parameter or rule file that does not parse, an input no rule accepts, a value
    the selected rule rejects, and an effectively empty primary layer. It is a
    ``ValueError``.

    Example:
        >>> from pathlib import Path
        >>> from apb2.api import ConversionError, ParseRuleCompiler
        >>> try:
        ...     ParseRuleCompiler.detect(Path("report.tsv"), None)
        ... except ConversionError as error:
        ...     print(error)
        parameter-free packaged conversion requires --software (software= in Python)
    """
