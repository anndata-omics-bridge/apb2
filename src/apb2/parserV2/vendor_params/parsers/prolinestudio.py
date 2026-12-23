"""ProlineStudio workbook parameter parser."""

from __future__ import annotations

import math
import re
from importlib.util import find_spec
from pathlib import Path
from typing import IO

import pandas as pd

from apb2.parserV2.search_parameters.model import ModType, Parameters, SearchedModification
from apb2.parserV2.vendor_params.parsers.shared.common import (
    homogenize_paren_mods,
    modifications,
    normalization_switch,
    number,
    tolerance_from_text,
)
from apb2.parserV2.vendor_params.parsers.shared.errors import ParamsError

_SOFTWARE = "ProlineStudio"
_PEPTIDE_NORMALIZATION = "peptide stat apply normalization"


def _unique(frame: pd.DataFrame, name: str) -> object:
    if name not in frame.index:
        raise ParamsError(f"ProlineStudio parameters lack the {name!r} row")
    row = frame.loc[name]
    if isinstance(row, pd.DataFrame):
        raise ParamsError(f"ProlineStudio parameter {name!r} appears in more than one row")
    values = list(dict.fromkeys(row.dropna().tolist()))
    if len(values) != 1:
        raise ParamsError(f"ProlineStudio parameter {name!r} is not constant: {values!r}")
    return values[0]


def _count(frame: pd.DataFrame, name: str) -> int:
    """Read a count the workbook may store as a decimal, truncated as ``int(float())`` does."""
    text = str(_unique(frame, name))
    value = number(text, _SOFTWARE, name)
    if not math.isfinite(value):
        raise ParamsError(f"ProlineStudio {name} must be a finite number, not {text!r}")
    return int(value)


def _mods(value: object, mod_type: ModType) -> list[SearchedModification]:
    tokens = (
        token for part in str(value).split(";") for token in homogenize_paren_mods(part.strip(), {})
    )
    return modifications(tokens, mod_type)


def _sheet(source: Path | IO[bytes] | IO[str], name: str) -> pd.DataFrame:
    """Read one parameter sheet, keyed by its first column; a missing sheet is a ``ValueError``."""
    return pd.read_excel(source, sheet_name=name, header=None, index_col=0, engine="calamine")


def _required_sheet(source: Path | IO[bytes] | IO[str], name: str) -> pd.DataFrame:
    """Read a parameter sheet the parser needs; a file without it is no ProlineStudio workbook."""
    from python_calamine import CalamineError

    try:
        return _sheet(source, name)
    except (CalamineError, OSError, ValueError) as error:
        raise ParamsError(f"not a ProlineStudio workbook: {error}") from error


def _version(source: Path | IO[bytes] | IO[str]) -> str | None:
    """Read the version, which a workbook without its statistics sheet or row does not state."""
    try:
        statistics = _sheet(source, "Dataset statistics and infos")
    except ValueError:
        return None
    if "version" not in statistics.index:
        return None
    return str(_unique(statistics, "version"))


def _normalization(quant: pd.DataFrame) -> str | None:
    """Read the peptide normalization switch, which rescales the ``abundance_`` columns."""
    labels = [str(label).strip() for label in quant.index]
    if _PEPTIDE_NORMALIZATION not in labels:
        return None
    value = str(quant.iloc[labels.index(_PEPTIDE_NORMALIZATION), 0]).strip().lower()
    return normalization_switch(value == "true")


def extract_params(source: Path | IO[bytes] | IO[str]) -> Parameters:
    """Parse ProlineStudio's parameter sheets from its result workbook.

    Raises:
        ParamsError: The file is no ProlineStudio workbook, lacks a sheet or row this parser
            reads, or holds a value of the wrong kind, such as text where a number belongs.
    """
    if find_spec("python_calamine") is None:
        raise ParamsError("ProlineStudio parameter reading requires pip install 'apb2[excel]'")
    search = _required_sheet(source, "Search settings and infos")
    required = {
        "software_name",
        "software_version",
        "enzymes",
        "max_missed_cleavages",
        "fixed_ptms",
        "variable_ptms",
        "peptide_charge_states",
        "peptide_mass_error_tolerance",
        "fragment_mass_error_tolerance",
    }
    if not required <= set(search.index.astype(str)):
        raise ParamsError("not a ProlineStudio parameter workbook")
    charge_states = str(_unique(search, "peptide_charge_states"))
    charges = [int(value) for value in re.findall(r"(\d+)\+", charge_states)]
    if not charges:
        raise ParamsError(f"ProlineStudio peptide_charge_states names no charge: {charge_states!r}")
    imports = _required_sheet(source, "Import and filters")
    fdr = str(_unique(imports, "psm_filter_expected_fdr"))
    psm_fdr = number(fdr, _SOFTWARE, "psm_filter_expected_fdr") / 100.0
    length_match = re.search(r"\[threshold_value=([0-9]+)]", str(_unique(imports, "psm_filter_2")))
    quant = _required_sheet(source, "Quant config")
    version = _version(source)
    precursor = str(_unique(search, "peptide_mass_error_tolerance"))
    fragment = str(_unique(search, "fragment_mass_error_tolerance"))
    return Parameters(
        software_name="ProlineStudio",
        software_version=version,
        quantification_software="ProlineStudio",
        quantification_software_version=version,
        acquisition_method="DDA",
        search_engine=str(_unique(search, "software_name")),
        search_engine_version=str(_unique(search, "software_version")),
        ident_fdr_psm=psm_fdr,
        enable_match_between_runs=any(
            "cross assignment" in str(value).lower() for value in quant.index
        ),
        precursor_mass_tolerance=tolerance_from_text(precursor),
        fragment_mass_tolerance=tolerance_from_text(fragment),
        enzyme=str(_unique(search, "enzymes")),
        allowed_miscleavages=_count(search, "max_missed_cleavages"),
        min_peptide_length=int(length_match.group(1)) if length_match else None,
        fixed_mods=_mods(_unique(search, "fixed_ptms"), ModType.fixed),
        variable_mods=_mods(_unique(search, "variable_ptms"), ModType.variable),
        min_precursor_charge=min(charges),
        max_precursor_charge=max(charges),
        abundance_normalization_ions=_normalization(quant),
    )
