"""AlphaPept parameter-file parser (YAML)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import IO

from pydantic import BaseModel, ConfigDict

from apb2.parserV2.search_parameters.model import (
    MassTolerance,
    ModType,
    Parameters,
    SearchedModification,
)
from apb2.parserV2.vendor_params.parsers.shared.common import (
    load_yaml,
    modifications,
    read_text,
    tolerance_unit,
)

_PREFIX_NAMES = {"ox": "Oxidation", "c": "Carbamidomethyl", "a": "Acetyl"}
"""AlphaPept's lowercase modification prefixes, as its result sequences also write them."""
_MOD_RE = re.compile(r"([a-z]+)([<>]?)([A-Z^])")


class _AlphaPeptModel(BaseModel):
    """Strict-enough base for the consumed AlphaPept YAML sections."""

    model_config = ConfigDict(extra="ignore")


class _Summary(_AlphaPeptModel):
    version: str


class _Fasta(_AlphaPeptModel):
    protease: str
    mods_fixed: list[str]
    mods_fixed_terminal: list[str]
    mods_fixed_terminal_prot: list[str]
    mods_variable: list[str]
    mods_variable_terminal: list[str]
    mods_variable_terminal_prot: list[str]
    n_missed_cleavages: int
    n_modifications_max: int
    pep_length_min: int
    pep_length_max: int


class _Search(_AlphaPeptModel):
    ppm: bool
    prec_tol: float
    frag_tol: float
    protein_fdr: float
    peptide_fdr: float


class _Features(_AlphaPeptModel):
    iso_charge_min: int
    iso_charge_max: int


class _Workflow(_AlphaPeptModel):
    match: bool


class _AlphaPeptDocument(_AlphaPeptModel):
    summary: _Summary
    fasta: _Fasta
    search: _Search
    features: _Features
    workflow: _Workflow


def _map_modifications(
    declared: list[str], mod_type: ModType, *, protein: bool = False
) -> list[SearchedModification]:
    """Resolve AlphaPept modification codes.

    A code is a lowercase prefix and a residue (``oxM``, ``cC``). Terminal codes put ``<``
    (N-term) or ``>`` (C-term) before the residue, which is ``^`` for any residue (``a<^``).
    Protein-terminal codes carry no mark of their own: AlphaPept applies those in the
    ``*_terminal_prot`` lists to the protein before digestion, so ``protein`` says so.
    """
    return modifications((_mod_token(code.strip(), protein) for code in declared), mod_type)


def _mod_token(code: str, protein: bool) -> str:
    match = _MOD_RE.fullmatch(code)
    if match is None:
        return code
    prefix, terminus, residue = match.groups()
    name = _PREFIX_NAMES.get(prefix, prefix)
    if not terminus:
        return f"{residue}[{name}]"
    site = ("Protein " if protein else "") + ("N-term" if terminus == "<" else "C-term")
    return f"{site}[{name}]" if residue == "^" else f"{site} {residue}[{name}]"


def extract_params(source: Path | IO[bytes] | IO[str]) -> Parameters:
    """Parse an AlphaPept YAML configuration file into :class:`Parameters`.

    Mirrors ``proteobench.io.params.alphapept.extract_params``.
    """
    record = _AlphaPeptDocument.model_validate(load_yaml(read_text(source), "AlphaPept"))
    summary = record.summary
    fasta = record.fasta
    search = record.search
    features = record.features
    workflow = record.workflow

    unit = tolerance_unit("ppm" if search.ppm else "Da")

    return Parameters(
        software_name="AlphaPept",
        software_version=summary.version,
        search_engine="AlphaPept",
        search_engine_version=summary.version,
        enzyme="Trypsin" if fasta.protease == "trypsin" else fasta.protease,
        allowed_miscleavages=fasta.n_missed_cleavages,
        fixed_mods=_map_modifications(fasta.mods_fixed + fasta.mods_fixed_terminal, ModType.fixed)
        + _map_modifications(fasta.mods_fixed_terminal_prot, ModType.fixed, protein=True),
        variable_mods=_map_modifications(
            fasta.mods_variable + fasta.mods_variable_terminal, ModType.variable
        )
        + _map_modifications(fasta.mods_variable_terminal_prot, ModType.variable, protein=True),
        max_mods=fasta.n_modifications_max,
        min_peptide_length=fasta.pep_length_min,
        max_peptide_length=fasta.pep_length_max,
        precursor_mass_tolerance=MassTolerance(mode="absolute", value=search.prec_tol, unit=unit),
        fragment_mass_tolerance=MassTolerance(mode="absolute", value=search.frag_tol, unit=unit),
        ident_fdr_protein=search.protein_fdr,
        ident_fdr_psm=search.peptide_fdr,
        min_precursor_charge=features.iso_charge_min,
        max_precursor_charge=features.iso_charge_max,
        enable_match_between_runs=workflow.match,
        # The primary layer ms1_int_sum_apex_dn is the output of AlphaPept's delayed normalization.
        abundance_normalization_ions="Delayed normalization",
    )
