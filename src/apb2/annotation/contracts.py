"""Small public capabilities returned by sample-annotation compilation."""

from __future__ import annotations

from typing import Protocol

from apb2.annotation.data.model import AnnotationMatches, AnnotationResult
from apb2.parserV2.parse_quant.data.parsed import ParsedLevels


class Annotation(Protocol):
    """A validated sample annotation bound to exactly one parsed dataset."""

    @property
    def matches(self) -> AnnotationMatches:
        """Return completed per-level matching evidence.

        ``matches.levels`` maps each level name to its match: ``coverage`` counts matched and
        unmatched observations and annotation rows, and ``corrections`` lists the accepted fuzzy
        corrections.

        Example:
            >>> from pathlib import Path
            >>> from apb2.api import AnnotationCompiler, read_parsed_levels
            >>> parsed = read_parsed_levels(Path("results/maxquant_astral.h5mu"))  # doctest: +SKIP
            >>> parser = AnnotationCompiler().compile(Path("samples.tsv"))  # doctest: +SKIP
            >>> match = parser.parse(parsed).matches.levels["protein"]  # doctest: +SKIP
            >>> match.coverage.matched_observation_count, match.corrections  # doctest: +SKIP
            (6, ())
        """
        ...

    def annotate(self) -> AnnotationResult:
        """Apply this annotation to the dataset against which it was validated.

        The stored matches are used, not computed again.

        Returns:
            The annotated result and one report per level.

        Raises:
            AnnotationError: The result's record for this annotation convention is not an
                object.

        Example:
            >>> from pathlib import Path
            >>> from apb2.api import AnnotationCompiler, read_parsed_levels
            >>> parsed = read_parsed_levels(Path("results/maxquant_astral.h5mu"))  # doctest: +SKIP
            >>> parser = AnnotationCompiler().compile(Path("samples.tsv"))  # doctest: +SKIP
            >>> result = parser.parse(parsed).annotate()  # doctest: +SKIP
            >>> result.parsed.levels["protein"].obs.frame.columns  # doctest: +SKIP
            ['Raw_file', 'Experiment', 'group']
        """
        ...


class AnnotationParser(Protocol):
    """A convention parser bound to one already loaded annotation source."""

    def parse(self, parsed: ParsedLevels, /) -> Annotation:
        """Validate and match the source, then construct a dataset-bound annotation.

        Each level is matched on its own. The source's identifiers are validated on every
        call, and the ``unmatched`` policy is checked before an annotation is constructed.

        Args:
            parsed: The result to annotate; it is not changed.

        Returns:
            The annotation bound to ``parsed``.

        Raises:
            AnnotationError: The source's identifiers are invalid, such as a null or repeated
                key; a level matches no observation; or the policy cannot be met, such as
                complete coverage with ``unmatched="error"``.

        Example:
            >>> from pathlib import Path
            >>> from apb2.api import AnnotationCompiler, read_parsed_levels
            >>> parsed = read_parsed_levels(Path("results/maxquant_astral.h5mu"))  # doctest: +SKIP
            >>> compiler = AnnotationCompiler(unmatched="error")
            >>> annotation = compiler.compile(Path("samples.tsv")).parse(parsed)  # doctest: +SKIP
            >>> sorted(annotation.matches.levels)  # doctest: +SKIP
            ['peptide', 'peptidoform', 'peptidoform_ion', 'protein']
        """
        ...
