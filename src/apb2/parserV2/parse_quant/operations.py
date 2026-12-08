"""The compiler's semantic input: source requirements and executable column operations.

The parent facade chooses computations from authored declarations, without retaining storage
models. Source resolution binds these same objects to available inputs and execution phases.
Only coercion and layer parsing still need construction here: their numeric notation comes
from the physical source. Stateless duplicate policies are immutable registry entries;
``keep_best`` is built from its ranking column.

These contracts compose inward settings and behavior, so they live here rather than in the
independent parameters leaf. The parser itself consumes only the bound runtime collaborators.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import polars as pl

from apb2.parserV2.parse_quant.axis_columns import (
    BooleanAxisCoercer,
    CoalesceColumn,
    IntegerAxisCoercer,
    JoinNonemptyColumn,
    MarkerColumn,
    NumberAxisCoercer,
    ProformaFragmentColumn,
    ProformaIonColumn,
    ProteinListAxisCoercer,
    StringAxisCoercer,
)
from apb2.parserV2.parse_quant.contracts import (
    AxisValueCoercer,
    DuplicatePolicy,
    FeatureValuePolicy,
    LayerValueParser,
    RowSelection,
)
from apb2.parserV2.parse_quant.data.parsed import LevelHierarchy
from apb2.parserV2.parse_quant.decomposition import BestRankedRows, EveryRow
from apb2.parserV2.parse_quant.duplicates import (
    AggregateNumericDuplicates,
    ErrorOnDuplicates,
    EveryRowFeatureValue,
    ExtremeFeatureValue,
    FirstFeatureValue,
    KeepBestDuplicate,
    RankedFeatureValue,
    SameValueDuplicates,
)
from apb2.parserV2.parse_quant.modifications import (
    PlainSequenceStripper,
    SequenceColumn,
    TokenRegexStripper,
)
from apb2.parserV2.parse_quant.parameters.axis import (
    AxisColumnSelection,
    AxisLogicalType,
    FeatureRanking,
)
from apb2.parserV2.parse_quant.parameters.level import JsonValue, QuantificationLevel
from apb2.parserV2.parse_quant.parameters.measurements import (
    DuplicateMode,
    LayerValueDeclaration,
    PlainNumericLayerDeclaration,
    RegexNumericLayerDeclaration,
    WorkingMeasurements,
)
from apb2.parserV2.parse_quant.parameters.source import (
    InputContract,
    NumericTextFormat,
    SourceLayoutDeclaration,
)
from apb2.parserV2.parse_quant.value_parsing import (
    FactorLayerParser,
    PlainNumericLayerParser,
    RegexNumericLayerParser,
)

# ----------------------------------------------------------------------------- registries

type ComputedOperation = (
    CoalesceColumn
    | JoinNonemptyColumn
    | SequenceColumn
    | PlainSequenceStripper
    | TokenRegexStripper
    | ProformaIonColumn
    | ProformaFragmentColumn
    | MarkerColumn
)


@dataclass(frozen=True, slots=True)
class WorkingAxisConfiguration:
    """One axis's physical selections and already constructed computations."""

    final_key_columns: tuple[str, ...]
    required_selections: tuple[AxisColumnSelection, ...]
    optional_selections: tuple[AxisColumnSelection, ...]
    computed: tuple[ComputedOperation, ...]
    declared_order: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RetainedFields:
    """The columns and layers a level keeps even when they carry no information."""

    obs: frozenset[str]
    var: frozenset[str]
    layers: frozenset[str]


@dataclass(frozen=True, slots=True)
class WorkingParseConfiguration:
    """Pydantic-free source requirements and operations produced by the facade."""

    level: QuantificationLevel
    software_name: str
    hierarchy: LevelHierarchy
    input: InputContract
    source_layout: SourceLayoutDeclaration
    forbidden_columns: frozenset[str]
    obs: WorkingAxisConfiguration
    var: WorkingAxisConfiguration
    measurements: WorkingMeasurements
    column_roles: Mapping[str, str]
    provenance: Mapping[str, JsonValue]
    retained: RetainedFields

    def accepts_header(self, header: tuple[str, ...]) -> bool:
        """Whether all required physical sources occur in a candidate header."""
        required = {
            selection.source
            for axis in (self.obs, self.var)
            for selection in axis.required_selections
        } | set(self.source_layout.required_packed_sources())
        return required <= set(header) and all(
            self.source_layout.has_layer_source(layer.source, header)
            for layer in self.measurements.required_layers
        )


_DUPLICATE_POLICIES: Mapping[DuplicateMode, DuplicatePolicy] = {
    "error": ErrorOnDuplicates(),
    "same": SameValueDuplicates(),
    "sum": AggregateNumericDuplicates(pl.Expr.sum),
}
"""One policy per stateless duplicate mode; keep_best is built from its ranking instead."""

NUMERIC_DUPLICATE_MODES: frozenset[DuplicateMode] = frozenset({"sum"})
"""Modes that reduce numbers, so their layers must be plain numeric and read as numbers."""


def make_axis_coercer(
    logical_type: AxisLogicalType,
    number_format: NumericTextFormat,
    separator: str | None = None,
) -> AxisValueCoercer:
    """Construct the coercion one logical type names under this source's number notation."""
    if logical_type == "integer":
        return IntegerAxisCoercer(notation=number_format)
    if logical_type == "number":
        return NumberAxisCoercer(notation=number_format)
    if logical_type == "boolean":
        return BooleanAxisCoercer()
    if logical_type == "protein_list":
        return ProteinListAxisCoercer(separator)
    return StringAxisCoercer()


def duplicate_policy_for(mode: DuplicateMode) -> DuplicatePolicy:
    """Select the policy one stateless duplicate mode names."""
    if mode == "keep_best":
        raise ValueError("keep_best is built from its ranking layer; use duplicate_policy")
    return _DUPLICATE_POLICIES[mode]


def duplicate_policy(measurements: WorkingMeasurements) -> DuplicatePolicy | KeepBestDuplicate:
    """The duplicate policy one rule's measurements declare, keep_best with its ranking."""
    ranking = measurements.duplicate_ranking
    if measurements.duplicate_mode != "keep_best":
        return duplicate_policy_for(measurements.duplicate_mode)
    if ranking is None:
        raise ValueError("keep_best duplicates need the layer they rank by")
    return KeepBestDuplicate(by=ranking.layer, highest=ranking.highest, summed=ranking.summed)


def feature_value_policy(
    selection: AxisColumnSelection, numbers: NumericTextFormat
) -> FeatureValuePolicy:
    """Construct the resolution one var column's duplicate mode names."""
    source, mode = selection.source, selection.duplicates
    if isinstance(mode, FeatureRanking):
        return RankedFeatureValue(source, mode.by, highest=mode.highest, notation=numbers)
    if mode == "keep_first":
        return FirstFeatureValue(source)
    if mode == "every_row":
        return EveryRowFeatureValue(
            source, selection.resolved, ProteinListAxisCoercer(selection.separator)
        )
    return ExtremeFeatureValue(source, largest=mode == "max", notation=numbers)


def row_selection(
    keys: tuple[str, ...],
    resolutions: Sequence[AxisColumnSelection],
    numbers: NumericTextFormat,
) -> RowSelection:
    """Select each feature's best-ranked rows where var columns rank them; else keep every row.

    The rule schema lets a level rank by one column only, so every ranking here is the same.
    """
    ranked = {
        selection.source: selection.duplicates
        for selection in resolutions
        if isinstance(selection.duplicates, FeatureRanking)
    }
    rankings = set(ranked.values())
    if not rankings:
        return EveryRow()
    if len(rankings) > 1:
        raise ValueError(f"var columns {sorted(ranked)} rank a feature's rows by different columns")
    (ranking,) = rankings
    return BestRankedRows(keys, tuple(ranked), ranking.by, ranking.highest, numbers)


def make_layer_parser(
    layer_name: str, value: LayerValueDeclaration, numbers: NumericTextFormat
) -> LayerValueParser:
    """Configure raw presence and canonical parsing together from one layer declaration."""
    if isinstance(value, PlainNumericLayerDeclaration):
        return PlainNumericLayerParser(
            layer_name=layer_name,
            missing_values=value.missing_values,
            missing_at_or_below=value.missing_at_or_below,
            missing_tokens=value.missing_tokens,
            number_format=numbers,
            numeric_type=value.type,
        )
    if isinstance(value, RegexNumericLayerDeclaration):
        return RegexNumericLayerParser(
            layer_name=layer_name,
            missing_values=value.missing_values,
            missing_at_or_below=value.missing_at_or_below,
            missing_tokens=value.missing_tokens,
            pattern=value.pattern,
            number_format=numbers,
            numeric_type=value.type,
        )
    return FactorLayerParser(categories=value.categories)
