"""Software-name → parameter-parser dispatch."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import IO

from apb2.parserV2.search_parameters.model import Parameters
from apb2.parserV2.vendor_params.parsers.alphadia import extract_params as _alphadia_extract
from apb2.parserV2.vendor_params.parsers.alphapept import extract_params as _alphapept_extract
from apb2.parserV2.vendor_params.parsers.diann import extract_params as _diann_extract
from apb2.parserV2.vendor_params.parsers.fragpipe import extract_params as _fragpipe_extract
from apb2.parserV2.vendor_params.parsers.i2masschroq import (
    extract_params as _i2masschroq_extract,
)
from apb2.parserV2.vendor_params.parsers.maxquant import extract_params as _maxquant_extract
from apb2.parserV2.vendor_params.parsers.metamorpheus import (
    extract_params as _metamorpheus_extract,
)
from apb2.parserV2.vendor_params.parsers.msangel import extract_params as _msangel_extract
from apb2.parserV2.vendor_params.parsers.peaks import extract_params as _peaks_extract
from apb2.parserV2.vendor_params.parsers.prolinestudio import (
    extract_params as _prolinestudio_extract,
)
from apb2.parserV2.vendor_params.parsers.quantms import extract_params as _quantms_extract
from apb2.parserV2.vendor_params.parsers.sage import extract_params as _sage_extract
from apb2.parserV2.vendor_params.parsers.shared.errors import ParamsError
from apb2.parserV2.vendor_params.parsers.spectronaut import (
    extract_params as _spectronaut_extract,
)
from apb2.parserV2.vendor_params.parsers.wombat import extract_params as _wombat_extract

type ParameterSource = Path | IO[bytes] | IO[str]
type ParameterInput = ParameterSource | tuple[ParameterSource, ...]
type ParseFn = Callable[[ParameterInput], Parameters]
type _SingleSourceParseFn = Callable[[ParameterSource], Parameters]


def _sources(value: ParameterInput) -> tuple[ParameterSource, ...]:
    """Normalize one source or an explicit source tuple without treating paths as sequences."""
    return value if isinstance(value, tuple) else (value,)


def _require_source_count(
    value: ParameterInput,
    *,
    software: str,
    expected: int,
) -> tuple[ParameterSource, ...]:
    sources = _sources(value)
    if len(sources) != expected:
        raise ParamsError(
            f"{software} requires exactly {expected} parameter sources; received {len(sources)}"
        )
    return sources


def _single_source(
    software: str,
    extract: _SingleSourceParseFn,
) -> ParseFn:
    """Adapt one-source vendor implementations to the public registry contract."""

    def parse(value: ParameterInput, /) -> Parameters:
        (source,) = _require_source_count(value, software=software, expected=1)
        return extract(source)

    return parse


def _parse_metamorpheus(value: ParameterInput, /) -> Parameters:
    """Adapt MetaMorpheus's explicit TOML + version-text pair."""
    file_a, file_b = _require_source_count(
        value,
        software="MetaMorpheus",
        expected=2,
    )
    return _metamorpheus_extract(file_a, file_b)


def _parse_quantms(value: ParameterInput, /) -> Parameters:
    """Adapt quantms's explicit versions-YAML + params-JSON pair."""
    file_a, file_b = _require_source_count(
        value,
        software="quantms",
        expected=2,
    )
    return _quantms_extract(file_a, file_b)


_alphadia_parse = _single_source("AlphaDIA", _alphadia_extract)
_alphapept_parse = _single_source("AlphaPept", _alphapept_extract)
_diann_parse = _single_source("DIA-NN", _diann_extract)
_fragpipe_parse = _single_source("FragPipe", _fragpipe_extract)
_i2masschroq_parse = _single_source("i2MassChroQ", _i2masschroq_extract)
_maxquant_parse = _single_source("MaxQuant", _maxquant_extract)
_msangel_parse = _single_source("MSAngel", _msangel_extract)
_peaks_parse = _single_source("PEAKS", _peaks_extract)
_prolinestudio_parse = _single_source("ProlineStudio", _prolinestudio_extract)
_sage_parse = _single_source("Sage", _sage_extract)
_spectronaut_parse = _single_source("Spectronaut", _spectronaut_extract)
_wombat_parse = _single_source("WOMBAT-P", _wombat_extract)

_REGISTRY: dict[str, ParseFn] = {
    "alphadia": _alphadia_parse,
    "alphapept": _alphapept_parse,
    "dia-nn": _diann_parse,
    "diann": _diann_parse,
    "fragpipe": _fragpipe_parse,
    "i2masschroq": _i2masschroq_parse,
    "maxquant": _maxquant_parse,
    "metamorpheus": _parse_metamorpheus,
    "msangel": _msangel_parse,
    "peaks": _peaks_parse,
    "prolinestudio": _prolinestudio_parse,
    "quantms": _parse_quantms,
    "sage": _sage_parse,
    "spectronaut": _spectronaut_parse,
    "wombat-p": _wombat_parse,
    "wombatp": _wombat_parse,
}


def get_parser(software: str) -> ParseFn:
    """Look up a parser by software name (case-insensitive)."""
    key = software.lower()
    if key not in _REGISTRY:
        raise ParamsError(
            f"no parameter parser registered for {software!r}; available: {sorted(_REGISTRY)}"
        )
    return _REGISTRY[key]


def parse_params(path: ParameterInput, software: str) -> Parameters:
    """Look up a parser and run it on one source or an explicit source tuple.

    ``apb2.api`` exports this function as ``parse_search_parameters``. Its result is the
    ``Parameters`` record ``ParseRuleCompiler.parameters`` also holds.

    Args:
        path: A parameter file, as a path or an open binary or text file, or a tuple of the
            two files MetaMorpheus (settings TOML, version text) and quantms (versions YAML,
            parameters JSON) write, in either order.
        software: The software whose parameter grammar to use, matched ignoring case:
            ``alphadia``, ``alphapept``, ``diann`` (or ``dia-nn``), ``fragpipe``,
            ``i2masschroq``, ``maxquant``, ``metamorpheus``, ``msangel``, ``peaks``,
            ``prolinestudio``, ``quantms``, ``sage``, ``spectronaut`` or ``wombatp`` (or
            ``wombat-p``).

    Returns:
        The typed search parameters.

    Raises:
        ParamsError: No parser is registered for ``software``, the parser takes a different
            number of files, the file is not in the parser's format or not UTF-8 text, it
            lacks a field the parser reads, or it holds text where a number belongs.
        json.JSONDecodeError: A JSON parameter file is malformed.
        pydantic.ValidationError: The values read break the ``Parameters`` schema, such as a
            minimum charge above the maximum.
        OSError: A parameter file cannot be opened.

    Example:
        >>> from pathlib import Path
        >>> from apb2.api import parse_search_parameters
        >>> parameters = parse_search_parameters(  # doctest: +SKIP
        ...     Path("maxquant_dda_astral/mqpar.xml"), "MaxQuant"
        ... )
        >>> parameters.enzyme, parameters.ident_fdr_protein  # doctest: +SKIP
        ('Trypsin/P', 0.05)
    """
    return get_parser(software)(path)
