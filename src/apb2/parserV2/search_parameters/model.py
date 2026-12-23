"""Typed parameter models for proteomics search-engine settings.

This is a **storage schema**: it declares what a search-parameter record is, rejects illegal
states, and serializes to JSON for ``uns``. It does not interpret vendor text. Each vendor
parser reads its own format and hands over values of exactly the declared types — a
``MassTolerance``, a ``Probability``, a ``list[SearchedModification]`` — so there is one place
per concept rather than a parser that stringifies and a validator that parses the string back.
The ``mode="before"`` coercers that used to re-parse those strings are gone; do not reintroduce one.

It sits below both vendor parameter parsing, which builds the record, and result I/O, which
stores it and publishes its JSON Schema, so neither keeps a copy.
"""

from __future__ import annotations

import math
import re
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeFloat,
    NonNegativeInt,
    PositiveInt,
    field_validator,
    model_validator,
)

AcquisitionMethod = Literal["DDA", "DIA", "unknown"]
ToleranceUnit = Literal["ppm", "Da"]
ToleranceMode = Literal["absolute", "automatic"]

# Vendor CSV cells and XML attributes arrive blank, as a placeholder word, or as a pandas
# ``NaN``. All of them mean "this file does not say", which is the one text interpretation the
# schema still owns because it is about absence rather than about any vendor's grammar.
_MISSING_STRINGS = {"", "-", "none", "nan", "n/a", "na", "not specified", "unknown", "placeholder"}

_ACCESSION_RE = re.compile(r"^(UNIMOD|MOD):\d+$", re.IGNORECASE)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ModType(StrEnum):
    """Whether a modification was searched as fixed, variable, or unknown."""

    fixed = "fixed"
    variable = "variable"
    unknown = "unknown"


class SearchedModification(_Strict):
    """A modification declared in a search-engine parameter file.

    Part of the parameter schema, not of modification domain knowledge: it is parsed from a
    vendor parameter file and carries no sequence localization; the sequence normalizer
    handles localization independently.
    """

    name: str
    accession: str | None = None
    mod_type: ModType = ModType.unknown
    target: str | None = None
    position: str | None = "Anywhere"
    mass_delta: float | None = None
    source: str | None = None

    @field_validator("accession")
    @classmethod
    def _valid_accession(cls, value: str | None) -> str | None:
        if value is not None and not _ACCESSION_RE.match(value):
            raise ValueError("accession must look like UNIMOD:35 or MOD:00425")
        return value


type Probability = Annotated[float, Field(ge=0, le=1)]
"""A probability in the closed interval [0, 1], stored as a bare number."""


class MassTolerance(_Strict):
    """Mass tolerance centered at the theoretical mass.

    Mass tolerances are physically symmetric: a vendor saying
    ``[-20 ppm, 20 ppm]`` and a vendor saying ``20 ppm`` mean the same
    thing — a ± half-width around the theoretical peak. APB stores
    only that half-width as ``value`` plus a ``unit``. Asymmetric
    ranges are rejected where they are read; we have not seen a tool
    that actually means ``[-10 ppm, +30 ppm]`` in earnest.
    """

    value: NonNegativeFloat | None = None
    unit: ToleranceUnit | None = None
    mode: ToleranceMode
    label: str | None = None

    @model_validator(mode="after")
    def _validate_shape(self) -> MassTolerance:
        if self.mode == "absolute":
            if self.value is None:
                raise ValueError("absolute tolerance requires value")
            if self.unit is None:
                raise ValueError("absolute tolerance requires unit")
        else:
            if self.unit is not None:
                raise ValueError("automatic tolerance cannot define unit")
            if self.value is not None:
                raise ValueError("automatic tolerance cannot define numeric bounds")
        return self


class Parameters(_Strict):
    """Proteomics search-parameter record with typed fields."""

    software_name: str | None = None
    """The software that wrote the parameter file."""
    software_version: str | None = None
    """The software's version as the file records it."""
    quantification_software: str | None = None
    """The software that quantified the results, where the file names one, such as DIA-NN
    run inside a FragPipe workflow; rule detection then also considers its result rules."""
    quantification_software_version: str | None = None
    """The quantification software's version."""
    acquisition_method: AcquisitionMethod = "unknown"
    """The acquisition method: ``DDA``, ``DIA`` or ``unknown``."""
    search_engine: str | None = None
    """The engine that identified the spectra, such as Andromeda in MaxQuant or MSFragger in
    FragPipe."""
    search_engine_version: str | None = None
    """The search engine's version."""
    ident_fdr_psm: Probability | None = None
    """The false discovery rate threshold for PSMs, between 0 and 1."""
    ident_fdr_peptide: Probability | None = None
    """The false discovery rate threshold for peptides, between 0 and 1."""
    ident_fdr_protein: Probability | None = None
    """The false discovery rate threshold for proteins, between 0 and 1."""
    enable_match_between_runs: bool | None = None
    """Whether match-between-runs was on."""
    precursor_mass_tolerance: MassTolerance | None = None
    """The precursor mass tolerance."""
    fragment_mass_tolerance: MassTolerance | None = None
    """The fragment mass tolerance."""
    enzyme: str | None = None
    """The protease as the software names it, such as ``Trypsin/P``."""
    semi_enzymatic: bool | None = None
    """Whether one peptide terminus may lie outside an enzyme cleavage site."""
    allowed_miscleavages: NonNegativeInt | None = None
    """The maximum number of missed cleavages per peptide."""
    min_peptide_length: NonNegativeInt | None = None
    """The shortest peptide searched, in residues."""
    max_peptide_length: NonNegativeInt | None = None
    """The longest peptide searched, in residues."""
    fixed_mods: list[SearchedModification] = Field(default_factory=list)
    """The fixed modifications searched."""
    variable_mods: list[SearchedModification] = Field(default_factory=list)
    """The variable modifications searched."""
    max_mods: NonNegativeInt | None = None
    """The maximum number of variable modifications per peptide."""
    min_precursor_charge: PositiveInt | None = None
    """The lowest precursor charge searched."""
    max_precursor_charge: PositiveInt | None = None
    """The highest precursor charge searched."""
    min_precursor_mz: NonNegativeFloat | None = None
    """The lowest precursor m/z searched."""
    max_precursor_mz: NonNegativeFloat | None = None
    """The highest precursor m/z searched."""
    min_fragment_mz: NonNegativeFloat | None = None
    """The lowest fragment m/z searched."""
    max_fragment_mz: NonNegativeFloat | None = None
    """The highest fragment m/z searched."""
    quantification_method: str | None = None
    """The quantification method as the software names it, such as
    ``QuantUMS high-precision``."""
    # Whether the quantification step merged a peptidoform's charge states into one value.
    # This decides the quantification *level* of the result table, not just its content: a
    # charge-collapsed export is peptidoform-level even when the tool's file carries a
    # charge column (Sage writes -1 there). Parsing rules gate level availability on it.
    combine_charge_states: bool | None = None
    """Whether quantification merged a peptidoform's charge states into one value; rules use
    it to tell an ion-level table from a peptidoform-level one."""
    protein_inference: str | None = None
    """The protein inference setting as the software names it."""
    abundance_normalization_ions: str | bool | None = None
    """The normalization applied to the primary layer's abundances:
    the tool's method name, ``Normalization enabled`` for an on/off switch, or
    ``No normalization`` when the primary layer is not normalized. A setting that only changes
    other outputs does not count."""
    predictors_library: str | None = None
    """Where the spectral library's predicted values come from, as the software reports
    it, such as ``AlphaPeptDeep``."""
    # Two vendors report unrelated quantities here: DIA-NN a scan-window radius in scans,
    # Spectronaut an ion-mobility extraction window that can read "Dynamic". Splitting them into
    # two fields is an open schema question; the union is deliberate until it is answered.
    scan_window: NonNegativeInt | str | None = None
    """DIA-NN's scan-window radius in scans, or Spectronaut's ion-mobility extraction
    window, which can read ``Dynamic``."""

    @field_validator(
        "software_name",
        "software_version",
        "quantification_software",
        "quantification_software_version",
        "search_engine",
        "search_engine_version",
        "enzyme",
        "quantification_method",
        "protein_inference",
        "abundance_normalization_ions",
        "predictors_library",
        mode="before",
    )
    @classmethod
    def _empty_strings_to_none(cls, value: object) -> object:
        return None if _is_missing(value) else value

    @model_validator(mode="after")
    def _validate_ranges(self) -> Parameters:
        _validate_order(self.min_precursor_charge, self.max_precursor_charge, "charge")
        _validate_order(self.min_peptide_length, self.max_peptide_length, "peptide length")
        _validate_order(self.min_precursor_mz, self.max_precursor_mz, "precursor m/z")
        _validate_order(self.min_fragment_mz, self.max_fragment_mz, "fragment m/z")
        return self


def _is_missing(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return bool(isinstance(value, str) and value.strip().lower() in _MISSING_STRINGS)


def _validate_order(
    minimum: int | float | None,
    maximum: int | float | None,
    label: str,
) -> None:
    if minimum is not None and maximum is not None and minimum > maximum:
        raise ValueError(f"minimum {label} cannot exceed maximum {label}")
