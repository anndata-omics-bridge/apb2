"""Compile one delimited annotation source into a source-bound parser."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import polars as pl

from apb2.annotation.application.policies import (
    AllAnnotationSelections,
    AnnotationApplication,
    BooleanAnnotationSelection,
    KeepUnmatchedAnnotation,
    MatchedAnnotationSelection,
    ObservationSelection,
    RequireCompleteAnnotation,
    SelectAnnotatedObservations,
)
from apb2.annotation.contracts import AnnotationParser
from apb2.annotation.data.model import AnnotationError
from apb2.annotation.prolfquapp import ProlfquappAnnotationParser, prolfquapp_signature
from apb2.annotation.sdrf import SdrfAnnotationParser, SdrfSource, sdrf_signature
from apb2.annotation.source.load import load_annotation_file, load_annotation_frame


class AnnotationCompiler:
    """User-configured parser for SDRF and generic delimited observation annotations.

    ``compile()`` loads one annotation table and returns a parser bound to it. The parser's
    ``parse(parsed)`` matches the table to one ``ParsedLevels`` and returns an annotation, and
    its ``annotate()`` returns the annotated result as an ``AnnotationResult``.

    Example:
        >>> import polars as pl
        >>> from apb2.api import AnnotationCompiler, ParsedLevel, ParsedLevels
        >>> level = ParsedLevel.build(
        ...     pl.DataFrame({"Raw_file": ["run_A", "run_B"]}),
        ...     ("Raw_file",),
        ...     pl.DataFrame({"protein": ["P1"]}),
        ...     ("protein",),
        ...     {},
        ...     primary_layer="Intensity",
        ...     abundance={"Intensity": pl.DataFrame({"a": [1.0], "b": [2.0]})},
        ... )
        >>> parsed = ParsedLevels({"protein": level}, uns={})
        >>> samples = pl.DataFrame({"raw.file": ["run_A", "run_B"], "group": ["A", "B"]})
        >>> parser = AnnotationCompiler(unmatched="error").compile(samples)
        >>> result = parser.parse(parsed).annotate()
        >>> result.parsed.levels["protein"].obs.frame.rows()
        [('run_A', 'A'), ('run_B', 'B')]
    """

    __slots__ = ("_application",)

    def __init__(
        self,
        unmatched: Literal["keep", "error", "drop"] = "keep",
        include: str | None = None,
    ) -> None:
        """Choose what happens to observations the annotation does not cover.

        Args:
            unmatched: ``keep`` them with null metadata, raise (``error``), or ``drop`` them.
            include: A Boolean annotation column that further selects observations; requires
                ``unmatched="drop"``.

        Raises:
            AnnotationError: ``include`` is given without ``unmatched="drop"``.

        Example:
            >>> from apb2.api import AnnotationCompiler, AnnotationError
            >>> compiler = AnnotationCompiler(unmatched="drop", include="include")
            >>> try:
            ...     AnnotationCompiler(include="include")
            ... except AnnotationError as error:
            ...     print(error)
            include requires unmatched='drop'
        """
        self._application = _application(unmatched, include)

    def compile(self, source: Path | pl.DataFrame) -> AnnotationParser:
        """Load once, verify the tabular convention, and return its bound parser.

        SDRF headers take precedence; other tables must carry a prolfquapp observation key: one
        column whose name starts with ``raw``, ``file``, ``run``, ``channel`` or ``Relative``,
        ignoring case.

        Args:
            source: A ``.csv`` or ``.tsv`` file, or the same table as a Polars frame.

        Returns:
            A parser bound to the loaded table. Its ``parse(parsed)`` matches the table to one
            ``ParsedLevels`` and can be called for several results.

        Raises:
            AnnotationError: The file is absent, has another suffix, cannot be decoded or holds
                no row; the table has neither SDRF headers nor a prolfquapp observation key; or
                an SDRF row is not label-free.

        Example:
            >>> from pathlib import Path
            >>> from apb2.api import AnnotationCompiler, read_parsed_levels
            >>> parsed = read_parsed_levels(Path("results/maxquant_astral.h5mu"))  # doctest: +SKIP
            >>> parser = AnnotationCompiler().compile(Path("samples.tsv"))  # doctest: +SKIP
            >>> result = parser.parse(parsed).annotate()  # doctest: +SKIP
            >>> result.parsed.levels["protein"].obs.frame.columns  # doctest: +SKIP
            ['Raw_file', 'Experiment', 'group']
        """
        loaded = (
            load_annotation_file(source)
            if isinstance(source, Path)
            else load_annotation_frame(source)
        )
        if sdrf_signature(loaded):
            return SdrfAnnotationParser(source=SdrfSource(loaded), application=self._application)
        if not prolfquapp_signature(loaded):
            raise AnnotationError("annotation table has no supported observation key")
        return ProlfquappAnnotationParser(source=loaded, application=self._application)


def _application(
    unmatched: Literal["keep", "error", "drop"], include: str | None
) -> AnnotationApplication:
    if unmatched == "drop":
        selections: list[ObservationSelection] = [MatchedAnnotationSelection()]
        if include is not None:
            selections.append(BooleanAnnotationSelection(include))
        return SelectAnnotatedObservations(AllAnnotationSelections(tuple(selections)))
    if include is not None:
        raise AnnotationError("include requires unmatched='drop'")
    return KeepUnmatchedAnnotation() if unmatched == "keep" else RequireCompleteAnnotation()
