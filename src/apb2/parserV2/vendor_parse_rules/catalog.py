"""Read the APB2-owned category catalogue for packaged quant-result rules."""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from apb2.parserV2.vendor_parse_rules.document import (
    RuleDocument,
    RuleNotApplicable,
    SearchParameterEvidence,
)
from apb2.parserV2.vendor_parse_rules.loader import PACKAGED, load_rule_document
from apb2.parserV2.vendor_parse_rules.schema.base import LEVELS, ModelBase, QuantificationLevel


@dataclass(frozen=True, slots=True)
class RuleVariant:
    """One packaged rule and its declared software-version range and levels.

    Attributes:
        rule: The rule document's path below the packaged documents folder, such as
            ``maxquant_wide/rules.json``; ``packaged_rule_declarations`` keys use this name.
        software_version_pattern: The regular expression searched in a software version to
            decide whether the rule applies. It describes a range, not a list of tested
            releases.
        levels: The quantification levels the rule declares, in its order.

    Example:
        >>> from apb2.api import get_rules
        >>> rules = {software.software_name: software for software in get_rules("DDA")}
        >>> variant = rules["MaxQuant"].variants[0]
        >>> variant.rule
        'maxquant_wide/rules.json'
        >>> variant.levels
        ('peptidoform_ion', 'peptidoform', 'peptide', 'protein')
    """

    rule: str
    software_version_pattern: str
    levels: tuple[QuantificationLevel, ...]


@dataclass(frozen=True, slots=True)
class SoftwareRules:
    """One result producer with the matching version-specific rule variants.

    Attributes:
        software_name: The producer's name as its rules spell it, such as ``MaxQuant`` or
            ``DIA-NN``.
        variants: One entry per matching packaged rule, sorted by ``rule``.

    Example:
        >>> from apb2.api import get_rules
        >>> dia = {software.software_name: software for software in get_rules("DIA")}
        >>> [variant.rule for variant in dia["DIA-NN"].variants]
        ['diann/v1_7/rules.json', 'diann/v1_8/rules.json', 'diann/v2/rules.json']
    """

    software_name: str
    variants: tuple[RuleVariant, ...]


class _Assignment(ModelBase):
    """Catalogue categories for one packaged rule path."""

    rule: str = Field(min_length=1)
    categories: tuple[str, ...]
    reason: str | None = None

    @model_validator(mode="after")
    def _unclassified_reason(self) -> _Assignment:
        if not self.categories and not self.reason:
            raise ValueError(f"unclassified rule {self.rule!r} requires a reason")
        if self.categories and self.reason is not None:
            raise ValueError(f"classified rule {self.rule!r} cannot have an unclassified reason")
        if len(self.categories) != len(set(self.categories)):
            raise ValueError(f"duplicate categories for rule {self.rule!r}")
        return self


class _Catalogue(ModelBase):
    """Strict boundary for the separate packaged category configuration."""

    categories: tuple[str, ...] = Field(min_length=1)
    assignments: tuple[_Assignment, ...]

    @model_validator(mode="after")
    def _valid_assignments(self) -> _Catalogue:
        if any(not category.strip() for category in self.categories):
            raise ValueError("category names must be nonempty")
        if len(self.categories) != len(set(self.categories)):
            raise ValueError("duplicate category names")
        rules = [assignment.rule for assignment in self.assignments]
        if len(rules) != len(set(rules)):
            raise ValueError("duplicate rule paths")
        unknown = {
            category
            for assignment in self.assignments
            for category in assignment.categories
            if category not in self.categories
        }
        if unknown:
            raise ValueError(f"unknown categories: {sorted(unknown)}")
        return self


class RuleCatalog:
    """Join category assignments to the current packaged rule inventory."""

    __slots__ = ("_categories", "_rules")

    def __init__(self, source: Path, packaged: tuple[Path, ...] = PACKAGED) -> None:
        catalogue = _Catalogue.model_validate_json(source.read_text(encoding="utf-8"))
        paths = {_rule_name(path): path for path in packaged}
        assigned = {assignment.rule for assignment in catalogue.assignments}
        missing = paths.keys() - assigned
        extra = assigned - paths.keys()
        if missing or extra:
            raise ValueError(
                f"rule catalogue differs from packaged rules: missing={sorted(missing)}, "
                f"unknown={sorted(extra)}"
            )
        self._categories = catalogue.categories
        self._rules: tuple[tuple[_Assignment, RuleDocument], ...] = tuple(
            (assignment, load_rule_document(paths[assignment.rule]))
            for assignment in catalogue.assignments
        )

    def get_rules(
        self, category: str, *, level: QuantificationLevel | None = None
    ) -> list[SoftwareRules]:
        """Return packaged producers and version-specific rules in one category."""
        if category not in self._categories:
            raise ValueError(f"unknown category {category!r}; available: {list(self._categories)}")
        if level is not None and level not in LEVELS:
            raise ValueError(f"unknown quantification level {level!r}; available: {list(LEVELS)}")
        grouped: dict[str, list[RuleVariant]] = defaultdict(list)
        for assignment, document in self._rules:
            if category not in assignment.categories or (
                level is not None and level not in document.levels
            ):
                continue
            grouped[document.software_name].append(
                RuleVariant(
                    rule=assignment.rule,
                    software_version_pattern=document.software_version_pattern,
                    levels=document.levels,
                )
            )
        return [
            SoftwareRules(
                software_name=name,
                variants=tuple(sorted(grouped[name], key=lambda variant: variant.rule)),
            )
            for name in sorted(grouped, key=lambda name: (name.casefold(), name))
        ]


def get_rules(category: str, level: QuantificationLevel | None = None) -> list[SoftwareRules]:
    """List packaged quant-result rules by APB2 category, optionally by level.

    Version patterns describe the declared rule range, not a finite list of tested releases.
    The catalogue does not guarantee that an arbitrary upload can be parsed without parameters.
    Parameter-parser-only software and ProteoBench-specific UI aliases are not listed.

    Args:
        category: An APB2 category, such as ``"DDA"`` or ``"DIA"``; a rule can belong to
            several.
        level: List only rules that declare this quantification level, such as
            ``"peptidoform_ion"``; ``None`` lists rules of every level.

    Returns:
        One ``SoftwareRules`` per result producer, sorted by name ignoring case.

    Raises:
        ValueError: ``category`` or ``level`` is unknown.

    Example:
        >>> from apb2.api import get_rules
        >>> rules = get_rules("DIA", level="peptidoform_ion")
        >>> names = [software.software_name for software in rules]
        >>> "DIA-NN" in names and "Spectronaut" in names
        True
    """
    source = Path(str(resources.files("apb2.parserV2.vendor_parse_rules"))) / "catalog.json"
    return RuleCatalog(source).get_rules(category, level=level)


_ACQUISITION: tuple[Literal["DDA", "DIA", "unknown"], ...] = ("DDA", "DIA", "unknown")
_COMBINE_CHARGE_STATES: tuple[bool | None, ...] = (True, False, None)


def packaged_rule_declarations() -> dict[tuple[str, str], tuple[str, ...]]:
    """Every distinct ``rule_json`` a packaged rule level can store, keyed by (rule, level).

    ``rule`` is the document path :class:`RuleVariant` names, such as ``maxquant_wide/rules.json``.
    Each value is exactly the text conversion stores in a level's ``rule_json``, once per
    distinct declaration that some search-parameter evidence selects, in first-selected order.

    Returns:
        A mapping from ``(rule, level)`` to the JSON texts of that level's declarations.

    Example:
        >>> import json
        >>> from apb2.api import packaged_rule_declarations
        >>> declarations = packaged_rule_declarations()
        >>> texts = declarations["maxquant_wide/rules.json", "protein"]
        >>> len(texts)
        1
        >>> declaration = json.loads(texts[0])
        >>> declaration["software_name"], declaration["quantification_level"]
        ('MaxQuant', 'protein')
    """
    declarations: dict[tuple[str, str], tuple[str, ...]] = {}
    for path in PACKAGED:
        document = load_rule_document(path)
        for level in document.levels:
            texts: dict[str, None] = {}
            for acquisition in _ACQUISITION:
                for combine in _COMBINE_CHARGE_STATES:
                    evidence = SearchParameterEvidence(
                        acquisition_method=acquisition, combine_charge_states=combine
                    )
                    try:
                        effective = document.rule(level, evidence)
                    except RuleNotApplicable:
                        continue
                    texts[json.dumps(effective.declaration.model_dump(mode="json"))] = None
            declarations[(_rule_name(path), level)] = tuple(texts)
    return declarations


def _rule_name(path: Path) -> str:
    """A packaged rules.json as its path below the documents directory."""
    root = Path(str(resources.files("apb2.parserV2.vendor_parse_rules.documents")))
    return path.relative_to(root).as_posix()
