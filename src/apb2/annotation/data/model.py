"""Innermost values exchanged by the sample-annotation workflow."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import polars as pl

from apb2.parserV2.parse_quant.data.parsed import ParsedLevelName, ParsedLevels


class AnnotationError(ValueError):
    """A sample annotation cannot be recognized, parsed, matched, or applied.

    ``AnnotationCompiler``, the parsers and annotations it returns, and ``SdrfSource`` raise it
    for expected failures. It is a ``ValueError``.

    Example:
        >>> import polars as pl
        >>> from apb2.api import AnnotationCompiler, AnnotationError
        >>> try:
        ...     AnnotationCompiler().compile(pl.DataFrame({"sample": ["A"]}))
        ... except AnnotationError as error:
        ...     print(error)
        annotation table has no supported observation key
    """


@dataclass(frozen=True, slots=True)
class AnnotationFileOrigin:
    """The resolved file from which an annotation was loaded."""

    path: Path

    @property
    def format(self) -> str:
        """The file's format, named by its suffix, such as ``tsv``."""
        return self.path.suffix.removeprefix(".").lower()


@dataclass(frozen=True, slots=True)
class InMemoryAnnotationOrigin:
    """Marker for a programmatically supplied Polars annotation."""


type AnnotationOrigin = AnnotationFileOrigin | InMemoryAnnotationOrigin

IN_MEMORY_ANNOTATION = InMemoryAnnotationOrigin()


@dataclass(frozen=True, slots=True)
class LoadedAnnotationSource:
    """One physically decoded tabular annotation source.

    ``headers`` holds the verbatim header text aligned with ``frame.columns``. Repeated headers
    keep their text there while the frame columns stay unique.
    """

    frame: pl.DataFrame
    origin: AnnotationOrigin
    headers: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AnnotationTable:
    """Validated sample rows and every identifier column accepted for matching."""

    frame: pl.DataFrame
    key_columns: tuple[str, ...]
    alias_columns: tuple[str, ...]
    origin: AnnotationOrigin


@dataclass(frozen=True, slots=True)
class AnnotationCoverage:
    """Counts and bounded mismatch evidence for one quantification level."""

    observation_count: int
    annotation_count: int
    matched_observation_count: int
    quant_only_count: int
    annotation_only_count: int
    quant_only_examples: tuple[str, ...]
    annotation_only_examples: tuple[str, ...]
    near_misses: Mapping[str, tuple[tuple[str, float], ...]]


@dataclass(frozen=True, slots=True)
class KeyCorrection:
    """One accepted fuzzy observation-to-annotation identifier correction."""

    observed: str
    expected: str
    score: float


@dataclass(frozen=True, slots=True)
class LevelAnnotationMatch:
    """Annotation aligned to one observation axis plus its matching evidence."""

    aligned: pl.DataFrame
    matched_rows: pl.Series
    coverage: AnnotationCoverage
    corrections: tuple[KeyCorrection, ...]


@dataclass(frozen=True, slots=True)
class AnnotationMatches:
    """Independent matching evidence for every parsed quantification level."""

    levels: Mapping[ParsedLevelName, LevelAnnotationMatch]


@dataclass(frozen=True, slots=True)
class LevelAnnotationReport:
    """Persistable evidence produced by applying one level's annotation."""

    coverage: AnnotationCoverage
    corrections: tuple[KeyCorrection, ...]
    columns_added: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AnnotationResult:
    """A newly annotated storage-neutral result and its per-level reports.

    An annotation's ``annotate()`` returns one; the result it annotated is unchanged.

    Attributes:
        parsed: The annotated result. Each level's ``obs`` gains the annotation's columns and,
            with ``unmatched="drop"``, keeps only the selected observations; each level's
            ``metadata`` records its report under the convention's name, such as ``sdrf`` or
            ``prolfquapp``.
        reports: Each level's report by level name: its ``coverage``, the accepted fuzzy
            ``corrections`` and the ``columns_added`` to ``obs``.

    Example:
        >>> from pathlib import Path
        >>> from apb2.api import AnnotationCompiler, read_parsed_levels, write_parsed_levels
        >>> parsed = read_parsed_levels(Path("results/maxquant_astral.h5mu"))  # doctest: +SKIP
        >>> compiler = AnnotationCompiler(unmatched="error")
        >>> parser = compiler.compile(Path("samples.tsv"))  # doctest: +SKIP
        >>> result = parser.parse(parsed).annotate()  # doctest: +SKIP
        >>> result.reports["protein"].columns_added  # doctest: +SKIP
        ('group',)
        >>> write_parsed_levels(result.parsed, Path("results/annotated.h5mu"))  # doctest: +SKIP
    """

    parsed: ParsedLevels
    reports: Mapping[ParsedLevelName, LevelAnnotationReport]
