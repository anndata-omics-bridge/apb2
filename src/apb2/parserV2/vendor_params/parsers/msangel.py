"""MSAngel JSON workflow parameter parser."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import IO, cast

from apb2.parserV2.search_parameters.model import (
    MassTolerance,
    ModType,
    Parameters,
    Probability,
    SearchedModification,
)
from apb2.parserV2.vendor_params.parsers.shared.common import (
    NO_NORMALIZATION,
    homogenize_paren_mods,
    modifications,
    number,
    read_text,
    tolerance_unit,
)
from apb2.parserV2.vendor_params.parsers.shared.errors import ParamsError

_SOFTWARE = "MSAngel"


def _count(text: str, field: str) -> int:
    """Read a count MSAngel may write as a decimal, truncated as ``int(float(text))`` does."""
    value = number(text, _SOFTWARE, field)
    if not math.isfinite(value):
        raise ParamsError(f"MSAngel {field} must be a finite number, not {text!r}")
    return int(value)


@dataclass(frozen=True, slots=True)
class MascotForm:
    """The Mascot form's named values; reading one the workflow lacks, or text where a number
    belongs, is a ``ParamsError``."""

    entries: dict[str, object]

    def __getitem__(self, name: str) -> str:
        if name not in self.entries:
            raise ParamsError(f"MSAngel Mascot parameter map lacks {name!r}")
        return str(self.entries[name])

    def get(self, name: str, default: str) -> str:
        """The value, or ``default`` for an entry the form may leave out."""
        return str(self.entries.get(name, default))

    def number(self, name: str) -> float:
        """The value of a required numeric entry."""
        return number(self[name], _SOFTWARE, name)

    def count(self, name: str) -> int:
        """The value of a required count, which MSAngel may write as a decimal."""
        return _count(self[name], name)


def _mods(value: str, mod_type: ModType) -> list[SearchedModification]:
    tokens = (
        token for part in value.split(",") for token in homogenize_paren_mods(part.strip(), {})
    )
    return modifications(tokens, mod_type)


def _search_form(engine: object) -> tuple[str, dict[str, object]]:
    """Read one ``[name, form]`` entry of ``searchEnginesWithForms``."""
    if not isinstance(engine, list) or len(cast("list[object]", engine)) != 2:
        raise ParamsError("MSAngel search engine entries must be [name, form] pairs")
    name, configuration = cast("list[object]", engine)
    if not isinstance(configuration, dict):
        raise ParamsError("MSAngel search engine form must be a mapping")
    return str(name), cast("dict[str, object]", configuration)


def _minimum_length(validation: dict[str, object]) -> int | None:
    """Read the PSM length threshold from a validation configuration's filters."""
    filters = validation.get("psmFilters", [])
    if not isinstance(filters, list):
        raise ParamsError("MSAngel psmFilters must be a list")
    min_length: int | None = None
    for raw_filter in cast("list[object]", filters):
        if isinstance(raw_filter, dict) and raw_filter.get("parameter") == "PEP_SEQ_LENGTH":
            length_filter = cast("dict[str, object]", raw_filter)
            if "threshold" not in length_filter:
                raise ParamsError("MSAngel PEP_SEQ_LENGTH filter lacks 'threshold'")
            min_length = _count(str(length_filter["threshold"]), "PEP_SEQ_LENGTH threshold")
    return min_length


def _operation_values(
    operations: list[object],
) -> tuple[tuple[str, dict[str, object]] | None, Probability | None, int | None]:
    """Extract the one search form and validation values from the operation list."""
    search: tuple[str, dict[str, object]] | None = None
    psm_fdr: Probability | None = None
    min_length: int | None = None
    for operation in operations:
        if not isinstance(operation, dict):
            continue
        engines = operation.get("searchEnginesWithForms")
        if isinstance(engines, list) and len(engines) == 1:
            search = _search_form(cast("list[object]", engines)[0])
        validation = operation.get("validationConfig")
        if isinstance(validation, dict):
            validation_values = cast("dict[str, object]", validation)
            if validation_values.get("psmExpectedFdr") is not None:
                fdr = str(validation_values["psmExpectedFdr"])
                psm_fdr = number(fdr, _SOFTWARE, "psmExpectedFdr") / 100
            length = _minimum_length(validation_values)
            if length is not None:
                min_length = length
    return search, psm_fdr, min_length


def _normalization(operations: list[object]) -> str | None:
    """Read the master-map normalization, which sets the exported ``abundance_`` columns.

    MSAngel runs no Proline post-processing that would reset them; ``NONE`` means it is off.
    """
    for operation in operations:
        if not isinstance(operation, dict):
            continue
        path: object = cast("dict[str, object]", operation).get("quantitationConfig")
        for key in ("lfqConfig", "masterMapCreationConfig", "normalizationMethod", "value"):
            path = cast("dict[str, object]", path).get(key) if isinstance(path, dict) else None
        if isinstance(path, str):
            return NO_NORMALIZATION if path == "NONE" else path
    return None


def _payload(source: Path | IO[bytes] | IO[str]) -> object:
    try:
        return json.loads(read_text(source))
    except json.JSONDecodeError as error:
        raise ParamsError(f"not an MSAngel parameter file: {error}") from error


def extract_params(source: Path | IO[bytes] | IO[str]) -> Parameters:
    """Parse the single-search-engine MSAngel workflow used for quantification.

    Raises:
        ParamsError: The file is no MSAngel workflow, lacks a value this parser reads, or holds
            a value of the wrong kind, such as text where MSAngel writes a number.
    """
    payload = _payload(source)
    if not isinstance(payload, dict) or not isinstance(payload.get("msAngelVersion"), str):
        raise ParamsError("not an MSAngel parameter file")
    operations = payload.get("operations")
    if not isinstance(operations, list):
        raise ParamsError("MSAngel operations are missing")
    search, psm_fdr, min_length = _operation_values(operations)
    if search is None:
        raise ParamsError("MSAngel requires exactly one search engine")
    engine, configuration = search
    if engine != "Mascot":
        raise ParamsError(f"unsupported MSAngel search engine: {engine!r}")
    parameter_map = configuration.get("paramMap")
    if not isinstance(parameter_map, dict):
        raise ParamsError("MSAngel Mascot parameter map is missing")
    values = MascotForm(cast("dict[str, object]", parameter_map))
    charges = [int(value) for value in re.findall(r"(\d+)\+", values.get("CHARGE", ""))]
    return Parameters(
        software_name="MSAngel",
        software_version=str(payload["msAngelVersion"]),
        quantification_software="MSAngel",
        quantification_software_version=str(payload["msAngelVersion"]),
        acquisition_method="DDA",
        search_engine=engine,
        ident_fdr_psm=psm_fdr,
        enable_match_between_runs=True,
        abundance_normalization_ions=_normalization(operations),
        precursor_mass_tolerance=MassTolerance(
            mode="absolute",
            value=values.number("TOL"),
            unit=tolerance_unit(values["TOLU"]),
        ),
        fragment_mass_tolerance=MassTolerance(
            mode="absolute",
            value=values.number("ITOL"),
            unit=tolerance_unit(values["ITOLU"]),
        ),
        enzyme=values["CLE"],
        allowed_miscleavages=values.count("PFA"),
        min_peptide_length=min_length,
        fixed_mods=_mods(values.get("MODS", ""), ModType.fixed),
        variable_mods=_mods(values.get("IT_MODS", ""), ModType.variable),
        min_precursor_charge=min(charges) if charges else None,
        max_precursor_charge=max(charges) if charges else None,
    )
