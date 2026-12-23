"""Sage parameter-file parser."""

from __future__ import annotations

import json
from pathlib import Path
from typing import IO

from pydantic import BaseModel, ConfigDict, Field, field_validator

from apb2.parserV2.search_parameters.model import (
    MassTolerance,
    ModType,
    Parameters,
    SearchedModification,
)
from apb2.parserV2.vendor_params.parsers.shared.common import (
    NO_NORMALIZATION,
    modifications,
    read_text,
    symmetric_tolerance,
)
from apb2.parserV2.vendor_params.parsers.shared.errors import ParamsError
from apb2.parserV2.vendor_params.parsers.shared.unimod import UNIMOD_REGISTRY, UnimodMatch

# Sage terminus codes: "[" / "]" protein N/C-term, "^" / "$" peptide N/C-term.
RESIDUE_MAP = {"[": "Protein N-term", "]": "Protein C-term", "^": "N-term", "$": "C-term"}


class _SageModel(BaseModel):
    """Strict-enough base for the consumed Sage JSON sections."""

    model_config = ConfigDict(extra="ignore")


class _Enzyme(_SageModel):
    missed_cleavages: int | None
    min_len: int
    max_len: int | None
    cleave_at: str | None
    restrict: str | None = None
    semi_enzymatic: bool | None = None


class _Database(_SageModel):
    enzyme: _Enzyme
    # ``int | float`` keeps a mass written without a decimal point as Sage wrote it.
    static_mods: dict[str, int | float]
    variable_mods: dict[str, list[int | float]]
    max_variable_mods: int


class _LfqSettings(_SageModel):
    combine_charge_states: bool | None = True


class _Quant(_SageModel):
    lfq_settings: _LfqSettings | None = None

    @field_validator("lfq_settings", mode="before")
    @classmethod
    def _empty_settings_are_absent(cls, value: object) -> object:
        """An empty ``lfq_settings`` states no LFQ stage, as an absent one does."""
        return value or None


class _SageDocument(_SageModel):
    version: str | None
    database: _Database
    quant: _Quant = Field(default_factory=_Quant)
    precursor_tol: dict[str, tuple[float, float]]
    fragment_tol: dict[str, tuple[float, float]]
    precursor_charge: tuple[int, int]


def _tolerance(declared: dict[str, tuple[float, float]]) -> MassTolerance:
    """Read Sage's ``{unit: [lower, upper]}`` tolerance."""
    for unit, (lower, upper) in declared.items():
        return symmetric_tolerance(lower, upper, unit)
    raise ParamsError(f"Sage tolerance declares no unit: {declared!r}")


def _static_mods(mods: dict[str, int | float], mod_type: ModType) -> list[SearchedModification]:
    """Resolve Sage ``static_mods`` ({site: mass})."""
    return modifications((_mod_token(site, mass) for site, mass in mods.items()), mod_type)


def _variable_mods(
    mods: dict[str, list[int | float]], mod_type: ModType
) -> list[SearchedModification]:
    """Resolve Sage ``variable_mods`` ({site: [masses]})."""
    return modifications(
        (_mod_token(site, mass) for site, masses in mods.items() for mass in masses), mod_type
    )


def _mod_token(site: str, mass: float) -> str:
    """Write one Sage site and mass as a ``Target[Name]`` token.

    A site is a residue (``C``), a terminus (``^``, ``[``) or a terminus and residue (``^Q``,
    ``[M``). Sage writes masses at any precision (``42.0``), so the mass matches a registry entry
    within the precision it was written at, capped at 0.02 Da.
    """
    terminus = RESIDUE_MAP.get(site[:1])
    residue = site[1:] if terminus else site
    decimals = len(repr(float(mass)).partition(".")[2])
    tolerance = max(0.001, min(0.5 * 10**-decimals, 0.02))
    match = UNIMOD_REGISTRY.find_by_mass(mass, tolerance=tolerance, residue=residue or None)
    name = match.entry.name if isinstance(match, UnimodMatch) else str(mass)
    if terminus is None:
        return f"{residue}[{name}]"
    return f"{terminus} {residue}[{name}]" if residue else f"{terminus}[{name}]"


def _enzyme(declared: _Enzyme) -> str:
    """Name the protease Sage's cleavage rule describes.

    ``restrict`` names the residue that blocks cleavage when it follows the cleavage site, so a
    null or absent ``restrict`` means nothing blocks it: cleaving after K and R regardless of a
    following proline is Trypsin/P, and blocking on proline is Trypsin.
    """
    cleave_at = str(declared.cleave_at)
    if cleave_at not in ("KR", "RK"):
        return cleave_at
    return "Trypsin" if declared.restrict == "P" else "Trypsin/P"


def extract_params(source: Path | IO[bytes] | IO[str]) -> Parameters:
    """Parse a Sage JSON parameter file into a :class:`Parameters` record.

    Accepts a filesystem path or an open file-like object (bytes or text).
    Field mapping mirrors ProteoBench's ``proteobench.io.params.sage.extract_params``
    so existing expected-output CSVs are reproduced unchanged.
    """
    record = _SageDocument.model_validate(json.loads(read_text(source)))
    database = record.database
    enzyme = database.enzyme

    # `quant.lfq_settings.combine_charge_states` decides whether `lfq.tsv` is ion- or
    # peptidoform-level: Sage's DOCS.md gives it default `true` ("Combine all charge states
    # for quantification"), and a combined row is written with `charge = -1`. Absent when the
    # run had no LFQ stage, in which case there is no charge-state decision to report.
    lfq_settings = record.quant.lfq_settings
    combine_charge_states = None if lfq_settings is None else lfq_settings.combine_charge_states

    return Parameters(
        software_name="Sage",
        software_version=record.version,
        combine_charge_states=combine_charge_states,
        search_engine="Sage",
        search_engine_version=record.version,
        enzyme=_enzyme(enzyme),
        semi_enzymatic=bool(enzyme.semi_enzymatic),
        allowed_miscleavages=enzyme.missed_cleavages,
        fixed_mods=_static_mods(database.static_mods, ModType.fixed),
        variable_mods=_variable_mods(database.variable_mods, ModType.variable),
        precursor_mass_tolerance=_tolerance(record.precursor_tol),
        fragment_mass_tolerance=_tolerance(record.fragment_tol),
        min_peptide_length=enzyme.min_len,
        max_peptide_length=enzyme.max_len,
        max_mods=database.max_variable_mods,
        min_precursor_charge=record.precursor_charge[0],
        max_precursor_charge=record.precursor_charge[1],
        enable_match_between_runs=True,
        abundance_normalization_ions=NO_NORMALIZATION,
    )
