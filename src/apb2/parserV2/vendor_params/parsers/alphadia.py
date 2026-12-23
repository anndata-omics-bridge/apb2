"""AlphaDIA parameter parser.

AlphaDIA ships a *run log*, not a config file: ANSI-coloured, timestamped, with the
resolved config rendered as an indented tree and overridden entries annotated
``[user defined, default: X]``::

    0:00:00.015201 PROGRESS: version: 1.10.3
    0:00:00.093070 INFO: │   ├──enzyme: trypsin/p [user defined, default: trypsin]
    0:00:00.093094 INFO: │   ├──fixed_modifications: Carbamidomethyl@C

Field mapping mirrors ``proteobench.io.params.alphadia`` so the two agree on what a
submission was searched with.
"""

from __future__ import annotations

import re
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
    automatic_tolerance,
    modifications,
    number,
    read_lines,
)
from apb2.parserV2.vendor_params.parsers.shared.errors import ParamsError

_ANSI_RE = re.compile(r"(\x9b|\x1b\[)[0-?]*[ -/]*[@-~]")
_TIMESTAMP_RE = re.compile(r"(\d+ days?,\s*)?(\d+):\d{2}:\d{2}\.?\d*")
_LEVEL_RE = re.compile(r"(PROGRESS|INFO|WARNING|ERROR|CRITICAL|DEBUG):")
_TREE_RE = re.compile(r"^\s*(├──|└──|│)\s*|\s*(├──|└──|│)\s*")
# An overridden entry renders as "value [user defined, default: other]"; the
# effective value is the one before the bracket.
_ANNOTATION_RE = re.compile(r"\s*[\[(]\s*user defined.*$", re.IGNORECASE)

# The version line AlphaDIA prints at startup. The config tree also contains a
# bare `version:` key (the schema version, "1" or "None"), so the software
# version must be anchored on the PROGRESS prefix rather than the key alone.
_VERSION_RE = re.compile(r"PROGRESS:\s*version:\s*(?P<version>\S+)")
_FLOAT_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")

_MODIFICATION_DELIMITER = ";"

# AlphaDIA names its protease in lowercase; the canonical display names are APB's.
_ENZYME_MAP = {"trypsin": "Trypsin", "trypsin/p": "Trypsin/P"}

_DIRECTLFQ_METHODS = frozenset({"directlfq", "varmodel_directlfq"})


def _whole(text: str, key: str) -> int:
    """Read an integer AlphaDIA prints as text, ``1`` or ``1.0``; any other value is an error."""
    stated = text.strip()
    message = f"AlphaDIA {key} must be a whole number, not {stated!r}"
    try:
        value = float(stated)
    except ValueError as error:
        raise ParamsError(message) from error
    if not value.is_integer():
        raise ParamsError(message)
    return int(value)


def _count(scalars: dict[str, str], key: str) -> int | None:
    """Read an optional integer setting."""
    value = scalars.get(key)
    return None if value is None else _whole(value, key)


def _flag(scalars: dict[str, str], key: str) -> bool | None:
    """Read an optional ``True``/``False`` setting."""
    value = scalars.get(key)
    if value is None:
        return None
    text = value.strip()
    if text not in {"True", "False"}:
        raise ParamsError(f"AlphaDIA {key} must be True or False, not {value!r}")
    return text == "True"


def _normalization(scalars: dict[str, str]) -> str | None:
    """Name the normalization of the primary layer, directLFQ's precursor intensities.

    ``normalize_lfq`` (up to 2.0) or ``normalize_directlfq`` (from 2.1) switches directLFQ's
    normalization off; the switch applies only to the directLFQ methods.
    """
    switch = scalars.get("normalize_directlfq", scalars.get("normalize_lfq"))
    stated_method = scalars.get("normalization_method")
    if switch is None and stated_method is None:
        return None
    method = (stated_method or "directlfq").split()[0]
    if method in _DIRECTLFQ_METHODS and switch is not None and switch.split()[0] == "False":
        return NO_NORMALIZATION
    return "DirectLFQ" if method == "directlfq" else method


def _clean(line: str) -> str:
    """Strip ANSI codes, timestamp, log level, and tree drawing characters."""
    for pattern in (_ANSI_RE, _TIMESTAMP_RE, _LEVEL_RE, _TREE_RE):
        line = pattern.sub("", line)
    return line.strip()


def _effective_value(value: str) -> str:
    """Drop the ``[user defined, default: …]`` annotation, keeping the applied value."""
    return _ANNOTATION_RE.sub("", value).strip()


# AlphaDIA (alphabase) terminus names.
_TERMINUS = {
    "Any_N-term": "N-term",
    "Any_C-term": "C-term",
    "Protein_N-term": "Protein N-term",
    "Protein_C-term": "Protein C-term",
}


def _homogenize_mods(mod_string: str | None, mod_type: ModType) -> list[SearchedModification]:
    """Render AlphaDIA ``Name@Residue`` tokens in APB's ProForma-like notation.

    ``Oxidation@M`` -> ``M[Oxidation]``;
    ``Acetyl@Protein_N-term`` -> ``Protein N-term[Acetyl]``;
    ``Gln->pyro-Glu@Q^Any_N-term`` -> ``N-term Q[Gln->pyro-Glu]``.
    """
    if mod_string is None:
        return []
    out: list[str] = []
    for raw in mod_string.split(_MODIFICATION_DELIMITER):
        token = raw.strip()
        if not token:
            continue
        if "@" in token:
            name, site = token.split("@", 1)
            residue, _, terminus = site.rpartition("^")
            terminus = terminus.replace(" ", "_")
            terminus = _TERMINUS.get(terminus, terminus.replace("_", " "))
            out.append(f"{terminus} {residue}[{name}]" if residue else f"{terminus}[{name}]")
        else:
            out.append(token)
    return modifications(out, mod_type)


def _nested_range(lines: list[str], start: int, key: str) -> tuple[int, int] | None:
    """Read the two-item ``- min``/``- max`` list that follows a bare range key.

    ``precursor_len:`` and friends print their bounds on the following indented
    lines rather than inline.
    """
    found: list[int] = []
    for raw in lines[start + 1 :]:
        cleaned = _effective_value(_clean(raw))
        if not cleaned:
            continue
        if not cleaned.startswith("-"):
            break
        found.append(_whole(cleaned.removeprefix("-"), key))
        if len(found) == 2:
            return found[0], found[1]
    return None


def _ppm(value: str) -> MassTolerance:
    """AlphaDIA reports both search tolerances in ppm.

    A tolerance of ``0`` means AlphaDIA calibrated it from the data rather than
    searching at zero width, so it reports the same automatic-calibration record
    other vendors produce.
    """
    text = value.strip()
    if not _FLOAT_RE.fullmatch(text):
        raise ParamsError(f"AlphaDIA ppm tolerance must be numeric, got {value!r}")
    numeric = abs(float(text))
    if numeric == 0:
        return automatic_tolerance()
    return MassTolerance(mode="absolute", value=numeric, unit="ppm")


def extract_params(source: Path | IO[bytes] | IO[str]) -> Parameters:
    """Parse an AlphaDIA run log into a :class:`Parameters` record.

    Raises :class:`ParamsError` when the file carries no AlphaDIA version banner,
    so a mis-routed parameter file degrades cleanly rather than yielding an empty
    record.
    """
    lines = read_lines(source)

    scalars: dict[str, str] = {}
    ranges: dict[str, tuple[int, int]] = {}
    version: str | None = None

    for index, raw in enumerate(lines):
        if version is None:
            banner = _VERSION_RE.search(_ANSI_RE.sub("", raw))
            if banner is not None:
                version = banner.group("version")

        cleaned = _clean(raw)
        if ":" not in cleaned:
            continue
        key, _, value = cleaned.partition(":")
        key, value = key.strip(), _effective_value(value)

        if not value and key in {"precursor_len", "precursor_charge"}:
            bounds = _nested_range(lines, index, key)
            if bounds is not None and key not in ranges:
                ranges[key] = bounds
            continue
        # The config tree is printed once; later log chatter reuses these words in
        # prose, so first occurrence wins.
        if value and key not in scalars:
            scalars[key] = value

    if version is None:
        raise ParamsError("no AlphaDIA version banner found; not an AlphaDIA run log")

    raw_fdr = scalars.get("fdr")
    fdr = None if raw_fdr is None else number(raw_fdr.strip(), "AlphaDIA", "fdr")
    length = ranges.get("precursor_len")
    charge = ranges.get("precursor_charge")
    precursor_tolerance = scalars.get("target_ms1_tolerance")
    fragment_tolerance = scalars.get("target_ms2_tolerance")

    return Parameters(
        software_name="AlphaDIA",
        software_version=version,
        search_engine="AlphaDIA",
        search_engine_version=version,
        acquisition_method="DIA",
        ident_fdr_psm=fdr,
        ident_fdr_protein=fdr,
        enable_match_between_runs=_flag(scalars, "mbr_step_enabled"),
        precursor_mass_tolerance=(
            None if precursor_tolerance is None else _ppm(precursor_tolerance)
        ),
        fragment_mass_tolerance=(None if fragment_tolerance is None else _ppm(fragment_tolerance)),
        enzyme=_ENZYME_MAP.get(scalars.get("enzyme", "").strip().lower(), scalars.get("enzyme")),
        allowed_miscleavages=_count(scalars, "missed_cleavages"),
        min_peptide_length=length[0] if length else None,
        max_peptide_length=length[1] if length else None,
        fixed_mods=_homogenize_mods(scalars.get("fixed_modifications"), ModType.fixed),
        variable_mods=_homogenize_mods(scalars.get("variable_modifications"), ModType.variable),
        max_mods=_count(scalars, "max_var_mod_num"),
        min_precursor_charge=charge[0] if charge else None,
        max_precursor_charge=charge[1] if charge else None,
        quantification_method="DirectLFQ",
        predictors_library="AlphaPeptDeep",
        abundance_normalization_ions=_normalization(scalars),
    )
