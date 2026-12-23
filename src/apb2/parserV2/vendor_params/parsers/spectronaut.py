"""Spectronaut settings-text parameter parser."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from apb2.parserV2.search_parameters.model import (
    MassTolerance,
    ModType,
    Parameters,
    Probability,
    SearchedModification,
)
from apb2.parserV2.vendor_params.parsers.shared.common import (
    NO_NORMALIZATION,
    automatic_tolerance,
    homogenize_paren_mods,
    modifications,
    number,
    read_lines,
    required_settings_value,
    settings_value,
    split_modifications,
    tolerance_unit,
    whole_number,
)
from apb2.parserV2.vendor_params.parsers.shared.errors import ParamsError

_Source = Path | IO[bytes] | IO[str]

_VENDOR_SYSTEM_MAP = {
    "Thermo": "Thermo Orbitrap",
    "Bruker": "TOF",
}
_TREE_PREFIX = " \t│├─└"
_CALIBRATION_UNITS = {"Static": "Th", "Relative": "ppm"}

# Fallback mapping for modifications without parenthesized residue specifiers.
MODIFICATION_MAPPING = {
    "Cys-Cys": "C[Disulfide]",
    "Cysteinyl": "C[Cysteinyl]",
    "Cysteinyl - carbamidomethyl": "C[Cysteinyl + Carbamidomethyl]",
}


def _homogenize_mods(raw_mods: str | None, mod_type: ModType) -> list[SearchedModification]:
    """Map a comma-delimited ``{name} ({residues})`` string to resolved modifications."""
    if raw_mods is None:
        return []
    return modifications(
        (
            token
            for mod in split_modifications(raw_mods)
            for token in homogenize_paren_mods(mod, MODIFICATION_MAPPING)
        ),
        mod_type,
    )


def _decimal(text: str, field: str) -> float:
    """Read a Spectronaut number, which uses a locale decimal comma in some exports."""
    return number(text.replace(",", "."), "Spectronaut", field)


def _qvalue(lines: list[str], term: str) -> Probability | None:
    """Read a Spectronaut q-value cutoff."""
    raw = settings_value(lines, term)
    if raw is None:
        return None
    return _decimal(raw, term.removesuffix(":"))


def _anchored_value(lines: list[str], term: str) -> str | None:
    """Read a setting whose name must start the line."""
    for line in lines:
        if line.startswith(term):
            return re.sub(r"^[\s:,\t]+|[\s:,\t]+$", "", line.removeprefix(term))
    return None


def _normalization(lines: list[str]) -> str | None:
    """Name Spectronaut's cross-run normalization and, when it ran, its strategy.

    Anchored, because "Input Normalization Strategy:" is a different setting.
    """
    cross_run = settings_value(lines, "Cross-Run Normalization:")
    if cross_run == "False":
        return NO_NORMALIZATION
    if cross_run != "True":
        return cross_run
    strategy = _anchored_value(lines, "Normalization Strategy:")
    return f"Cross-run ({strategy})" if strategy else "Cross-run"


def _required(lines: list[str], term: str) -> str:
    """Read a Spectronaut setting the parser cannot proceed without."""
    return required_settings_value(lines, term, software="Spectronaut")


def _required_whole_number(lines: list[str], term: str) -> int:
    """Read a whole-number Spectronaut setting the parser cannot proceed without."""
    return whole_number(_required(lines, term), "Spectronaut", term.removesuffix(":"))


def _peptide_charge_range(lines: list[str]) -> tuple[int | None, int | None]:
    """Read either Spectronaut's scalar charge or its enabled min/max range."""
    charge_raw = settings_value(lines, "Peptide Charge:")
    if charge_raw is None or charge_raw == "False":
        return None, None
    if charge_raw == "True":
        return (
            _required_whole_number(lines, "Min Charge:"),
            _required_whole_number(lines, "Max Charge:"),
        )
    charge = whole_number(charge_raw, "Spectronaut", "Peptide Charge")
    return charge, charge


@dataclass(frozen=True, slots=True)
class _SettingsSection:
    """A Spectronaut heading's value and the lines nested beneath it."""

    lines: list[str]
    value: str = ""

    def find(self, name: str) -> _SettingsSection | None:
        """Stop at the next sibling or ancestor, even when a setting is missing."""
        for index, line in enumerate(self.lines):
            label, _, value = line.lstrip(_TREE_PREFIX).partition(":")
            if label.rstrip() != name:
                continue
            depth = self._indent(line)
            end = index + 1
            while end < len(self.lines):
                child = self.lines[end]
                if child.lstrip(_TREE_PREFIX) and self._indent(child) <= depth:
                    break
                end += 1
            return _SettingsSection(self.lines[index + 1 : end], value.strip())
        return None

    @staticmethod
    def _indent(line: str) -> int:
        # Spacing after the branch marker varies even between siblings.
        return len(line) - len(line.lstrip(" \t│"))

    def tolerance(self, system: str, level: str, unit: str) -> MassTolerance:
        field = f"{level} Tolerance ({unit})"
        setting = self.find(field)
        if setting is None:
            raise ParamsError(f"Spectronaut {system} Main Search setting {field!r} is missing")
        value = re.split(r"\s", setting.value, maxsplit=1)[0]
        return MassTolerance(
            mode="absolute",
            value=_decimal(value, field),
            unit=tolerance_unit(unit),
        )


def _extract_tolerances(
    lines: list[str],
    system: str,
) -> tuple[MassTolerance | None, MassTolerance | None]:
    """Read the MS1 and MS2 tolerances Spectronaut states under its calibration mode.

    Spectronaut nests them: the ``Pulsar Search\\Tolerances`` block, then the instrument
    system, then ``Main Search``, whose calibration mode decides which unit the two numbers
    below it carry. ``Dynamic`` means it calibrated them from the data instead.
    """
    section = _SettingsSection(lines)
    for name in (r"Pulsar Search\Tolerances", system, "Main Search"):
        nested = section.find(name)
        if nested is None:
            return None, None
        section = nested
    if section.value == "Dynamic":
        return automatic_tolerance(), automatic_tolerance()
    unit = _CALIBRATION_UNITS.get(section.value)
    if unit is None:
        return None, None
    return section.tolerance(system, "MS1", unit), section.tolerance(system, "MS2", unit)


def extract_params(source: _Source) -> Parameters:
    """Parse a Spectronaut settings-export text file into :class:`Parameters`.

    Mirrors ``proteobench.io.params.spectronaut.read_spectronaut_settings``.
    """
    lines = read_lines(source)
    vendor = settings_value(lines, "Vendor:")
    if vendor not in _VENDOR_SYSTEM_MAP:
        raise ParamsError(
            f"not a Spectronaut settings export: unknown vendor {vendor!r}; "
            f"expected one of {sorted(_VENDOR_SYSTEM_MAP)}"
        )
    system = _VENDOR_SYSTEM_MAP[vendor]

    header = lines[0].split()
    if len(header) < 2:
        raise ParamsError(
            "not a Spectronaut settings export: the first line must read "
            f"'Spectronaut <version>', not {lines[0]!r}"
        )
    software_version = header[1]

    precursor_tol, fragment_tol = _extract_tolerances(lines, system)

    lines = [line.lstrip(_TREE_PREFIX).strip() for line in lines]
    ident_psm = _qvalue(lines, "Precursor Qvalue Cutoff:")
    ident_protein = _qvalue(lines, "Protein Qvalue Cutoff (Experiment):")

    min_z, max_z = _peptide_charge_range(lines)

    return Parameters(
        software_name="Spectronaut",
        software_version=software_version,
        search_engine="Spectronaut",
        search_engine_version=software_version,
        ident_fdr_psm=ident_psm,
        ident_fdr_protein=ident_protein,
        enable_match_between_runs=False,
        precursor_mass_tolerance=precursor_tol,
        fragment_mass_tolerance=fragment_tol,
        enzyme=settings_value(lines, "Enzymes / Cleavage Rules:"),
        semi_enzymatic=settings_value(lines, "Digest Type:") != "Specific",
        allowed_miscleavages=_required_whole_number(lines, "Missed Cleavages:"),
        max_peptide_length=_required_whole_number(lines, "Max Peptide Length:"),
        min_peptide_length=_required_whole_number(lines, "Min Peptide Length:"),
        fixed_mods=_homogenize_mods(settings_value(lines, "Fixed Modifications:"), ModType.fixed),
        # Anchored: "Variable Modifications:" also appears inside longer setting names.
        variable_mods=_homogenize_mods(
            _anchored_value(lines, "Variable Modifications:"), ModType.variable
        ),
        max_mods=_required_whole_number(lines, "Max Variable Modifications:"),
        min_precursor_charge=min_z,
        max_precursor_charge=max_z,
        scan_window=settings_value(lines, "XIC IM Extraction Window:"),
        quantification_method=settings_value(lines, "Quantity MS Level:"),
        protein_inference=settings_value(lines, "Inference Algorithm:"),
        abundance_normalization_ions=_normalization(lines),
    )
