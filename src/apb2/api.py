"""The one public APB2 module: vendor parsing, parsed results, and result files."""

from __future__ import annotations

from collections.abc import Mapping

from apb2.annotation.compiler import AnnotationCompiler
from apb2.annotation.data.model import AnnotationError, AnnotationResult
from apb2.annotation.sdrf import SdrfSource
from apb2.parserV2.compile import ParseRuleCompiler
from apb2.parserV2.parse_quant.data.errors import ConversionError
from apb2.parserV2.parse_quant.data.parsed import (
    FinalLayerTable,
    JsonValue,
    LevelHierarchy,
    ParsedLevel,
    ParsedLevels,
)
from apb2.parserV2.parse_quant.io.errors import ResultIOError
from apb2.parserV2.parse_quant.io.formats import read_parsed_levels, write_parsed_levels
from apb2.parserV2.parse_quant.io.json_representation import sidecar_path
from apb2.parserV2.parse_quant.io.uns_json import UnsJsonCodec
from apb2.parserV2.parse_quant.parser import LevelParseTimings
from apb2.parserV2.search_parameters.model import Parameters
from apb2.parserV2.vendor_params.parsers.shared.errors import ParamsError
from apb2.parserV2.vendor_params.parsers.shared.unimod import UNIMOD_REGISTRY
from apb2.parserV2.vendor_params.registry import parse_params as parse_search_parameters
from apb2.parserV2.vendor_parse_rules.catalog import (
    RuleVariant,
    SoftwareRules,
    get_rules,
    packaged_rule_declarations,
)
from apb2.parserV2.vendor_parse_rules.schema.axis import FIXED_COLUMNS
from apb2.parserV2.vendor_parse_rules.schema.base import QuantificationLevel
from apb2.parserV2.vendor_parse_rules.schema.roles import VAR_ROLES


def canonical_modification_names() -> Mapping[str, str]:
    """Return canonical modification names keyed by Unimod accession.

    The mapping covers the modifications in APB2's bundled Unimod registry.

    Returns:
        A read-only mapping from accession, such as ``UNIMOD:4``, to canonical name, such as
        ``Carbamidomethyl``.

    Example:
        >>> from apb2.api import canonical_modification_names
        >>> names = canonical_modification_names()
        >>> names["UNIMOD:4"], names["UNIMOD:35"]
        ('Carbamidomethyl', 'Oxidation')
    """
    return UNIMOD_REGISTRY.names_by_accession()


__all__ = [
    "FIXED_COLUMNS",
    "VAR_ROLES",
    "AnnotationCompiler",
    "AnnotationError",
    "AnnotationResult",
    "ConversionError",
    "FinalLayerTable",
    "JsonValue",
    "LevelHierarchy",
    "LevelParseTimings",
    "Parameters",
    "ParamsError",
    "ParseRuleCompiler",
    "ParsedLevel",
    "ParsedLevels",
    "QuantificationLevel",
    "ResultIOError",
    "RuleVariant",
    "SdrfSource",
    "SoftwareRules",
    "UnsJsonCodec",
    "canonical_modification_names",
    "get_rules",
    "packaged_rule_declarations",
    "parse_search_parameters",
    "read_parsed_levels",
    "sidecar_path",
    "write_parsed_levels",
]
