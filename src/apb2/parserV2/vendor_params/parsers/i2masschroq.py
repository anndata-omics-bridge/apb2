"""i2MassChroQ tabular parameter-file parser."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from apb2.parserV2.search_parameters.model import (
    MassTolerance,
    ModType,
    Parameters,
    SearchedModification,
)
from apb2.parserV2.vendor_params.parsers.shared.common import (
    NO_NORMALIZATION,
    modifications,
    number,
    read_lines,
    symmetric_tolerance,
    tolerance_unit,
    whole_number,
)
from apb2.parserV2.vendor_params.parsers.shared.errors import ParamsError
from apb2.parserV2.vendor_params.parsers.shared.unimod import UNIMOD_REGISTRY, UnimodMatch

_SOFTWARE = "i2MassChroQ"

# X!Tandem "quick" options are flags rather than mass shifts.
_QUICK_MODS = {
    "Acetyl(N-term)": ["Protein N-term[Acetyl]"],
    "Pyrolidone(N-term)": ["N-term Q[Gln->pyro-Glu]", "N-term E[Glu->pyro-Glu]"],
}
# Terminus markers: X!Tandem ``mass@[`` is the peptide N-term; Sage ``site:mass`` uses ``^``/``$``
# for peptide and ``[``/``]`` for protein termini. A residue may follow the marker (``^E``).
_XTANDEM_TERMINUS = {"[": "N-term", "]": "C-term", "^": "N-term", "$": "C-term"}
_SAGE_TERMINUS = {"[": "Protein N-term", "]": "Protein C-term", "^": "N-term", "$": "C-term"}


def _modifications(tokens: list[str], mod_type: ModType) -> list[SearchedModification]:
    """Resolve X!Tandem ``mass@site`` and Sage ``site:mass`` tokens."""
    return modifications((out for token in tokens for out in _mod_tokens(token)), mod_type)


def _mod_tokens(token: str) -> list[str]:
    """Write one i2MassChroQ modification as ``Target[Name]`` tokens; unknown ones pass through."""
    token = token.strip()
    if token in _QUICK_MODS:
        return _QUICK_MODS[token]
    if "@" in token:
        mass, site = token.split("@", 1)
        termini = _XTANDEM_TERMINUS
    elif ":" in token:
        site, mass = token.split(":", 1)
        termini = _SAGE_TERMINUS
    else:
        return [token]
    terminus = termini.get(site[:1])
    residue = site[1:] if terminus else site
    try:
        match = UNIMOD_REGISTRY.find_by_mass(float(mass), residue=residue or None)
    except ValueError:
        return [token]
    if not isinstance(match, UnimodMatch):
        return [token]
    name = match.entry.name
    if terminus is None:
        return [f"{aa}[{name}]" for aa in residue]
    return [f"{terminus} {residue}[{name}]" if residue else f"{terminus}[{name}]"]


@dataclass(frozen=True, slots=True)
class ExportValues:
    """An export's named text values; reading one the file lacks, or text where a number
    belongs, is a ``ParamsError``."""

    entries: dict[str, str]

    def __getitem__(self, name: str) -> str:
        if name not in self.entries:
            raise ParamsError(f"i2MassChroQ parameter export lacks {name!r}")
        return self.entries[name]

    def get(self, name: str) -> str | None:
        """The value, or ``None`` for an entry the export may leave out."""
        return self.entries.get(name)

    def number(self, name: str) -> float:
        """The value of a required numeric entry."""
        return number(self[name], _SOFTWARE, name)

    def integer(self, name: str) -> int:
        """The value of a required whole-number entry."""
        return whole_number(self[name], _SOFTWARE, name)

    def optional_number(self, name: str) -> float | None:
        """The numeric value, or ``None`` for an entry that is absent or empty."""
        raw = self.entries.get(name)
        return number(raw, _SOFTWARE, name) if raw else None

    def tokens(self, prefix: str) -> list[str]:
        """The non-empty values of every entry whose name starts with ``prefix``."""
        return [value for key, value in self.entries.items() if key.startswith(prefix) and value]


def _record(source: Path | IO[bytes] | IO[str]) -> ExportValues:
    values: dict[str, str] = {}
    for line in read_lines(source):
        key, separator, value = line.partition("\t")
        if separator:
            values[key] = value.strip()
    if "i2MassChroQ_VERSION" not in values:
        raise ParamsError("not an i2MassChroQ parameter file")
    return ExportValues(values)


def _xtandem(values: ExportValues) -> Parameters:
    precursor_unit = values["spectrum, parent monoisotopic mass error units"]
    lower = -values.number("spectrum, parent monoisotopic mass error minus")
    upper = values.number("spectrum, parent monoisotopic mass error plus")
    fragment = values.number("spectrum, fragment monoisotopic mass error")
    fragment_unit = values["spectrum, fragment monoisotopic mass error units"]
    fixed = [t for v in values.tokens("residue, modification mass") for t in v.split(",") if t]
    variable = [
        t for v in values.tokens("residue, potential modification mass") for t in v.split(",") if t
    ]
    if values.get("protein, quick acetyl") == "yes":
        variable.append("Acetyl(N-term)")
    if values.get("protein, quick pyrolidone") == "yes":
        variable.append("Pyrolidone(N-term)")
    missed_key = (
        "refine, maximum missed cleavage sites"
        if values.get("refine") == "yes"
        else "scoring, maximum missed cleavage sites"
    )
    return Parameters(
        software_name="i2MassChroQ",
        software_version=values["i2MassChroQ_VERSION"],
        quantification_software="i2MassChroQ",
        quantification_software_version=values["i2MassChroQ_VERSION"],
        acquisition_method="DDA",
        search_engine=(values.get("AnalysisSoftware_name") or "").replace("X! ", "X!"),
        search_engine_version=values.get("AnalysisSoftware_version"),
        ident_fdr_psm=values.optional_number("psm_fdr"),
        ident_fdr_peptide=values.optional_number("peptide_fdr"),
        ident_fdr_protein=values.optional_number("protein_fdr"),
        enable_match_between_runs=values.get("mcq_mbr") == "T",
        precursor_mass_tolerance=symmetric_tolerance(lower, upper, precursor_unit),
        fragment_mass_tolerance=MassTolerance(
            mode="absolute", value=fragment, unit=tolerance_unit(fragment_unit)
        ),
        enzyme=values.get("protein, cleavage site"),
        semi_enzymatic=values.get("protein, cleavage semi") == "yes",
        allowed_miscleavages=values.integer(missed_key),
        fixed_mods=_modifications(fixed, ModType.fixed),
        variable_mods=_modifications(variable, ModType.variable),
        max_precursor_charge=values.integer("spectrum, maximum parent charge"),
        abundance_normalization_ions=_normalization(values),
    )


def _normalization(values: ExportValues) -> str | None:
    """Name MCQR's normalization of the exported ``area``, which takes MCQR's ``areanorm``."""
    method = values.get("mcqr_normalization_method")
    return NO_NORMALIZATION if method == "no.norm" else method


def _sage_fields(values: ExportValues, name: str, count: int) -> list[str]:
    """Split a Sage entry that states ``count`` space-separated fields."""
    fields = values[name].split()
    if len(fields) != count:
        raise ParamsError(
            f"i2MassChroQ {name} must hold {count} space-separated values, not {values[name]!r}"
        )
    return fields


def _sage_tolerance(values: ExportValues, name: str) -> MassTolerance:
    lower, upper, unit = _sage_fields(values, name, 3)
    return symmetric_tolerance(number(lower, _SOFTWARE, name), number(upper, _SOFTWARE, name), unit)


def _sage(values: ExportValues) -> Parameters:
    minimum, maximum = (
        whole_number(value, _SOFTWARE, "sage_precursor_charge")
        for value in _sage_fields(values, "sage_precursor_charge", 2)
    )
    fixed = (values.get("sage_database_static_mods") or "").split()
    variable = (values.get("sage_database_variable_mods") or "").split()
    restriction = values.get("sage_database_enzyme_restrict") or ""
    enzyme = values.get("sage_database_enzyme_cleave_at") or ""
    if restriction:
        enzyme = f"{enzyme}|{restriction}"
    return Parameters(
        software_name="i2MassChroQ",
        software_version=values["i2MassChroQ_VERSION"],
        quantification_software="i2MassChroQ",
        quantification_software_version=values["i2MassChroQ_VERSION"],
        acquisition_method="DDA",
        search_engine="Sage",
        search_engine_version=values.get("AnalysisSoftware_version") or values.get("sage_version"),
        ident_fdr_psm=values.optional_number("psm_fdr"),
        ident_fdr_peptide=values.optional_number("peptide_fdr"),
        ident_fdr_protein=values.optional_number("protein_fdr"),
        enable_match_between_runs=values.get("mcq_mbr") == "T",
        precursor_mass_tolerance=_sage_tolerance(values, "sage_precursor_tol"),
        fragment_mass_tolerance=_sage_tolerance(values, "sage_fragment_tol"),
        enzyme=enzyme,
        semi_enzymatic=False,
        allowed_miscleavages=values.integer("sage_database_enzyme_missed_cleavages"),
        min_peptide_length=values.integer("sage_database_enzyme_min_len"),
        max_peptide_length=values.integer("sage_database_enzyme_max_len"),
        fixed_mods=_modifications(fixed, ModType.fixed),
        variable_mods=_modifications(variable, ModType.variable),
        max_mods=values.integer("sage_database_max_variable_mods"),
        min_precursor_charge=minimum,
        max_precursor_charge=maximum,
        min_fragment_mz=values.optional_number("sage_database_fragment_min_mz"),
        max_fragment_mz=values.optional_number("sage_database_fragment_max_mz"),
        abundance_normalization_ions=_normalization(values),
    )


def extract_params(source: Path | IO[bytes] | IO[str]) -> Parameters:
    """Parse one i2MassChroQ parameter export.

    Raises:
        ParamsError: The file is no i2MassChroQ export, lacks an entry the search engine's
            settings need, or holds text where a number belongs.
    """
    values = _record(source)
    engine = re.sub(r"\s+", "", values.get("AnalysisSoftware_name") or "").lower()
    if engine == "x!tandem":
        return _xtandem(values)
    if engine == "sage":
        return _sage(values)
    raise ParamsError(f"unsupported i2MassChroQ search engine: {engine!r}")
