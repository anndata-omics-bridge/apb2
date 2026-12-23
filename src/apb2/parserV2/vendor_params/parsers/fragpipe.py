"""FragPipe ``fragpipe.workflow`` parameter-file parser.

Two layouts are read, told apart by the entry that switched DIA-NN on before FragPipe 25:

- A workflow holding ``diann.run-dia-nn`` is FragPipe 24 or earlier. MSFragger searches, and
  IonQuant or DIA-NN quantifies.
- A workflow without it is FragPipe 25 or later. ``dia.run-dia-quant`` switches DIA
  quantification on, which FragDIA (``fragdia.run-fragdia``) or DIA-NN (``diann.run-diann``)
  runs; without it, MSFragger searches and IonQuant quantifies.
"""

from __future__ import annotations

import math
import re
import shlex
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import IO, NamedTuple, Protocol

from apb2.parserV2.search_parameters.model import (
    AcquisitionMethod,
    MassTolerance,
    ModType,
    Parameters,
    Probability,
    SearchedModification,
)
from apb2.parserV2.vendor_params.parsers.shared.common import (
    NO_NORMALIZATION,
    MassModificationMatch,
    automatic_tolerance,
    diann_normalization,
    lookup_mass_mod,
    modifications,
    normalization_switch,
    number,
    read_text,
    symmetric_tolerance,
    tolerance_unit,
    whole_number,
)
from apb2.parserV2.vendor_params.parsers.shared.errors import ParamsError
from apb2.parserV2.vendor_params.parsers.shared.unimod import UNIMOD_REGISTRY, UnimodMatch


class Parameter(NamedTuple):
    """One parsed FragPipe workflow entry."""

    name: str
    value: str | None
    comment: str | None


@dataclass(frozen=True, slots=True)
class ParsedWorkflow:
    """Typed values extracted from one FragPipe workflow document.

    A component version is ``None`` when the workflow does not declare it. That absence is
    what happened while reading the file, not a variant with its own behaviour: every reader
    asks the same question and reports "not stated", so there is nothing for a separate type
    to implement.

    ``tool_versions`` holds every ``# <tool> version <version>`` line by tool name, without
    the tools FragPipe reports as not installed (``N/A``).
    """

    header: str
    msfragger_version: str | None
    fragpipe_version: str | None
    diann_version: str | None
    tool_versions: dict[str, str]
    records: list[Parameter]


@dataclass(frozen=True, slots=True)
class WorkflowValues:
    """A workflow's named text values; reading one the file lacks is a ``ParamsError``, as for
    a file that is no FragPipe workflow, such as a DIA-NN log."""

    entries: dict[str, str]

    def __getitem__(self, name: str) -> str:
        if name not in self.entries:
            raise ParamsError(f"not a FragPipe workflow this parser reads: it lacks {name!r}")
        return self.entries[name]

    def get(self, name: str, default: str) -> str:
        """The value, or ``default`` for an entry the workflow may leave out."""
        return self.entries.get(name, default)

    def number(self, name: str) -> float:
        """The value of a required numeric entry; other text is a ``ParamsError``."""
        return number(self[name], _SOFTWARE, name)

    def integer(self, name: str) -> int:
        """The value of a required whole-number entry; other text is a ``ParamsError``."""
        return whole_number(self[name], _SOFTWARE, name)

    def text(self, name: str) -> str | None:
        """The value of an entry the workflow may leave out or leave blank, else ``None``."""
        return self.entries.get(name, "").strip() or None

    def is_true(self, name: str) -> bool:
        """Whether a switch is on; one the workflow leaves out is off."""
        return self.entries.get(name, "").strip().lower() == "true"

    def switch(self, name: str) -> bool | None:
        """A switch written as ``true``/``false`` or ``1``/``0``, else ``None``."""
        return _SWITCH.get(self.entries.get(name, "").strip().lower())

    def optional_number(self, name: str) -> float | None:
        """A numeric entry the workflow may leave out or blank; other text is a ``ParamsError``."""
        value = self.text(name)
        return None if value is None else number(value, _SOFTWARE, name)

    def optional_integer(self, name: str) -> int | None:
        """A whole-number entry the workflow may leave out or blank; other text is a ``ParamsError``."""
        value = self.text(name)
        return None if value is None else whole_number(value, _SOFTWARE, name)

    def fdr(self, name: str) -> Probability | None:
        """An FDR threshold, or ``None`` for one that filters nothing.

        FragDIA, DIA-NN and Philosopher keep every row at a threshold of 1 or more.
        """
        threshold = self.optional_number(name)
        return None if threshold is None or threshold >= 1 else threshold

    def charge(self, name: str) -> int | None:
        """A precursor charge the workflow may leave out; one below 1 is a ``ParamsError``."""
        charge = self.optional_integer(name)
        if charge is not None and charge < 1:
            raise ParamsError(f"FragPipe {name} must be at least 1, not {charge}")
        return charge


_SOFTWARE = "FragPipe"
_VERSION_NO_PATTERN = r"MSFragger-(.+)\.jar"
_DIANN_PATH_VERSION = re.compile(r"/diann/([^/]+)/", re.IGNORECASE)
_SWITCH = {"true": True, "1": True, "false": False, "0": False}

# "# <tool> version <version>" lines of the "# Version info:" block. The version is the rest of
# the line: some have several words, such as "# DIA-NN version 1.8.2 beta 8".
_VERSION_LINE = re.compile(r"^#\s*(?P<tool>\S.*?)\s+version\s+(?P<version>\S.*?)\s*$")
# What FragPipe writes as the version of a tool that is not installed.
_NOT_INSTALLED = frozenset({"n/a", "na", "null", "none"})

_DIANN_QUANT = {
    1: "Any LC (high accuracy)",
    2: "Any LC (high precision)",
    3: "Robust LC (high accuracy)",
    4: "Robust LC (high precision)",
}

# FragPipe 25 writes the index of the entry chosen in each drop-down of its DIA-NN panel. It
# runs DIA-NN 1.9 and later with ``diann.quantification-strategy-2`` and older DIA-NN with
# ``diann.quantification-strategy``, and always writes both.
_DIANN_QUANTUMS_STRATEGY = {
    0: "Legacy (direct)",
    1: "QuantUMS (high accuracy)",
    2: "QuantUMS (high precision)",
}
_DIANN_LC_STRATEGY = {
    0: "Any LC (high accuracy)",
    1: "Any LC (high precision)",
    2: "Robust LC (high accuracy)",
    3: "Robust LC (high precision)",
}
_DIANN_QUANTUMS_VERSION = (1, 9)
# The first DIA-NN version FragPipe runs without ``--relaxed-prot-inf``.
_DIANN_STRICT_INFERENCE_VERSION = (2, 0)

# Where the spectral library a FragPipe 25 DIA stage searches comes from.
_LIBRARY_USER = "User defined speclib"
_LIBRARY_PREDICTED = "FragCast"
_LIBRARY_TRANSFER_LEARNING = "FragCast (transfer learning)"
_LIBRARY_EMPIRICAL = "Empirical (MSFragger-DIA)"

# Enzymes whose missed cleavages MSFragger does not count: ``nonspecific`` digests into any
# subsequence and ``nocleavage`` keeps each sequence whole. FragPipe writes the cut residues
# ``@`` for both, as for a custom enzyme that does not cleave.
_NON_CLEAVING_ENZYMES = frozenset({"nonspecific", "nocleavage"})
_NON_CLEAVING_CUT = "@"
# ``msfragger.num_enzyme_termini`` of nonspecific cleavage, whichever enzyme is named.
_NONSPECIFIC_TERMINI = "0"

# FragPipe-specific labels that are outside APB's small canonical registry.
_VENDOR_MASS_TO_MOD = {
    4.025107: "Label:2H(4)",
    6.020129: "Label:13C(6)",
    8.014199: "Label:13C(6)15N(2)",
    10.008269: "Label:13C(6)15N(4)",
}
_MASS_TOLERANCE = 0.001
_SITE_RE = re.compile(r"([nc\[\]]?)([A-Z^*])")
"""One MSFragger variable-modification site: an optional terminus code and a residue."""
_TERMINUS = {"n": "N-term", "c": "C-term", "[": "Protein N-term", "]": "Protein C-term"}


@dataclass(frozen=True, slots=True)
class IdentificationFdrs:
    """The FDR thresholds a workflow's identification stage applied.

    A threshold is ``None`` where the stage reports none: DIA-NN reports PSM and protein FDR
    only, and a FragPipe 25 threshold of 1 or more filters nothing. That is an absent value
    rather than a second kind of stage: nothing downstream behaves differently, it just has
    one fewer threshold to record.
    """

    psm: Probability | None
    peptide: Probability | None
    protein: Probability | None


@dataclass(frozen=True, slots=True)
class Quantification:
    """The quantification stage a workflow declared, if it declared one.

    ``method`` is named by DIA-NN and FragDIA; IonQuant's label-free stage reports
    match-between-runs alone. ``match_between_runs`` is ``None`` where a FragPipe 25 workflow
    lacks the stage's switch. A workflow with no quantification stage yields ``None`` instead
    of an instance.
    """

    match_between_runs: bool | None
    method: str | None


@dataclass(frozen=True, slots=True)
class ChargeRange:
    """The precursor-charge bounds MSFragger searched.

    ``maximum`` is ``None`` unless the workflow overrides the charge range, in which case
    MSFragger's own default upper bound applies and the file does not state it.
    """

    minimum: int
    maximum: int | None


@dataclass(frozen=True, slots=True)
class Tolerances:
    """The precursor and fragment mass tolerances of the stage that searched the spectra."""

    precursor: MassTolerance | None
    fragment: MassTolerance | None


@dataclass(frozen=True, slots=True)
class PrecursorRange:
    """The precursor charges and m/z a search or its spectral library covers.

    A bound is ``None`` where the workflow does not state it.
    """

    min_charge: int | None
    max_charge: int | None
    min_mz: float | None
    max_mz: float | None


@dataclass(frozen=True, slots=True)
class Library:
    """The spectral library a FragPipe 25 DIA stage searches.

    ``source`` is ``None`` where the workflow neither builds nor names a library.
    ``precursors`` is what the library holds, and so what the stage can quantify.
    """

    source: str | None
    built_by_msfragger: bool
    precursors: PrecursorRange
    min_fragment_mz: float | None


@dataclass(frozen=True, slots=True)
class RunSettings:
    """What a workflow states about the stages that identified and quantified its runs.

    The digestion and modification settings are MSFragger's in every layout and are read
    apart. ``quantification_software`` names the software whose result rules read the
    quantified tables where they are not FragPipe's own.
    """

    software_version: str | None
    search_engine: str
    search_engine_version: str | None
    quantification_software: str | None
    quantification_software_version: str | None
    acquisition_method: AcquisitionMethod
    counts_missed_cleavages: bool
    tolerances: Tolerances
    fdrs: IdentificationFdrs
    quantification: Quantification | None
    precursors: PrecursorRange
    min_fragment_mz: float | None
    protein_inference: str | None
    abundance_normalization: str | None
    predictors_library: str | None


class DiaEngine(Protocol):
    """The engine that searches the library and quantifies a FragPipe 25 DIA workflow.

    FragDIA and DIA-NN state the same settings under entries of their own.
    """

    @property
    def name(self) -> str:
        """The engine's name."""
        ...

    @property
    def version(self) -> str | None:
        """The engine's version, where the workflow states one."""
        ...

    @property
    def result_software(self) -> str | None:
        """The software whose result rules read the engine's tables, if not FragPipe's."""
        ...

    def user_library(self) -> str | None:
        """The library file the user selected for the engine, if any."""
        ...

    def tolerances(self) -> Tolerances:
        """The mass tolerances the engine searches with."""
        ...

    def fdrs(self) -> IdentificationFdrs:
        """The q-value thresholds the engine filters with."""
        ...

    def quantification(self) -> Quantification:
        """The engine's match-between-runs switch and quantification method."""
        ...

    def normalization(self) -> str | None:
        """The normalization the engine applies to intensities across runs."""
        ...

    def protein_inference(self, library: Library) -> str | None:
        """The protein inference behind the proteins the engine reports."""
        ...


@dataclass(frozen=True, slots=True)
class FragDiaEngine:
    """FragDIA as the engine of a FragPipe 25 DIA workflow."""

    values: WorkflowValues
    version: str | None

    @property
    def name(self) -> str:
        """The engine's name."""
        return "FragDIA"

    @property
    def result_software(self) -> str | None:
        """``None``: FragPipe's own rules read FragDIA's tables."""
        return None

    def user_library(self) -> str | None:
        """The library file selected in the FragDIA panel, if any."""
        return self.values.text("fragdia.library")

    def tolerances(self) -> Tolerances:
        """FragDIA's tolerances, which it states in ppm."""
        return Tolerances(
            precursor=_ppm(self.values.optional_number("fragdia.precursor-tol")),
            fragment=_ppm(self.values.optional_number("fragdia.fragment-tol")),
        )

    def fdrs(self) -> IdentificationFdrs:
        """The run-specific precursor and peptide thresholds and the global protein one."""
        return IdentificationFdrs(
            psm=self.values.fdr("fragdia.run-precursor-q"),
            peptide=self.values.fdr("fragdia.run-peptide-q"),
            protein=self.values.fdr("fragdia.global-protein-q"),
        )

    def quantification(self) -> Quantification:
        """The two-pass search, which carries identifications across runs, and the method."""
        method = f"FragDIA ({self.values.get('fragdia.intensity-mode', '')})"
        if self.values.is_true("fragdia.maxlfq"):
            method += ", MaxLFQ"
        return Quantification(
            match_between_runs=self.values.switch("fragdia.two-pass"), method=method
        )

    def normalization(self) -> str | None:
        """FragDIA's normalization switch, which names no method."""
        enabled = self.values.switch("fragdia.normalization")
        return None if enabled is None else normalization_switch(enabled)

    def protein_inference(self, library: Library) -> str | None:
        """FragDIA's own inference, unless ``fragdia.cmd-opts`` switches it off.

        FragPipe runs FragDIA with ``--protein-inference 1``. With ``--protein-inference 0``
        FragDIA takes each precursor's protein from the library: an empirical library holds
        the protein Philosopher assigned from ProteinProphet's groups, and a predicted or
        user library those of the FASTA or of its maker, so no inference is reported.
        """
        choices = _option_values(
            self.values.get("fragdia.cmd-opts", ""), "--protein-inference", allow_equals=True
        )
        if not choices or choices[-1] != "0":
            return self.name
        if library.built_by_msfragger and not self.values.is_true(
            "phi-report.dont-use-prot-proph-file"
        ):
            return _protein_prophet(self.values)
        return None


@dataclass(frozen=True, slots=True)
class DiannEngine:
    """DIA-NN as the engine of a FragPipe 25 DIA workflow."""

    values: WorkflowValues
    version: str | None

    @property
    def name(self) -> str:
        """The engine's name."""
        return "DIA-NN"

    @property
    def result_software(self) -> str | None:
        """DIA-NN: its report is read by the DIA-NN result rules."""
        return self.name

    def user_library(self) -> str | None:
        """The library file selected in the DIA-NN panel, if any."""
        return self.values.text("diann.library")

    def tolerances(self) -> Tolerances:
        """DIA-NN's mass accuracies, which it calibrates unless ``diann.cmd-opts`` sets them.

        FragPipe passes DIA-NN no mass accuracy of its own.
        """
        options = self.values.get("diann.cmd-opts", "")
        return Tolerances(
            precursor=_diann_mass_accuracy(options, "--mass-acc-ms1"),
            fragment=_diann_mass_accuracy(options, "--mass-acc"),
        )

    def fdrs(self) -> IdentificationFdrs:
        """The run-specific precursor and protein thresholds; DIA-NN has no peptide one."""
        return IdentificationFdrs(
            psm=self.values.fdr("diann.run-specific-precursor-qvalue"),
            peptide=None,
            protein=self.values.fdr("diann.run-specific-protein-qvalue"),
        )

    def quantification(self) -> Quantification:
        """DIA-NN's match-between-runs switch and the strategy its version runs with."""
        older = _version_numbers(self.version)
        if older is not None and older < _DIANN_QUANTUMS_VERSION:
            method = _chosen_label(
                self.values.text("diann.quantification-strategy"), _DIANN_LC_STRATEGY
            )
        else:
            method = _chosen_label(
                self.values.text("diann.quantification-strategy-2"), _DIANN_QUANTUMS_STRATEGY
            )
        return Quantification(match_between_runs=self.values.switch("diann.mbr"), method=method)

    def normalization(self) -> str | None:
        """DIA-NN's normalization, which ``diann.cmd-opts`` can change while the switch is on."""
        enabled = self.values.switch("diann.diann-normalize-intensity")
        if enabled is None:
            return None
        if not enabled:
            return NO_NORMALIZATION
        return _diann_options_normalization(self.values.get("diann.cmd-opts", ""))

    def protein_inference(self, library: Library) -> str | None:
        """DIA-NN's inference where FragPipe asks for it, else the library's proteins.

        With ``diann.redo-protein-inference`` on, FragPipe gives DIA-NN the FASTA, and adds
        ``--relaxed-prot-inf`` for DIA-NN older than 2.0. With it off, FragPipe passes
        ``--no-prot-inf`` and DIA-NN keeps the library's proteins, so the workflow's
        ProteinProphet run, if any, is reported.
        """
        if not self.values.is_true("diann.redo-protein-inference"):
            return _protein_prophet(self.values)
        older = _version_numbers(self.version)
        if older is not None and older < _DIANN_STRICT_INFERENCE_VERSION:
            return "DIA-NN (relaxed)"
        return self.name


def _lookup_mod_name(mass: float, source_token: str, residue: str | None = None) -> str:
    """Resolve a display name, preserving the source mass when it is unknown.

    ``residue`` picks the residue's own entry where several share the mass: -17.0265 on Q is
    Gln->pyro-Glu, on C Ammonia-loss.
    """
    canonical = UNIMOD_REGISTRY.find_by_mass(mass, tolerance=_MASS_TOLERANCE, residue=residue)
    if isinstance(canonical, UnimodMatch):
        return canonical.entry.name
    vendor = lookup_mass_mod(mass, _VENDOR_MASS_TO_MOD, tol=_MASS_TOLERANCE)
    if isinstance(vendor, MassModificationMatch):
        return vendor.name
    return source_token.strip()


def _parse_fixed_mods(raw: str) -> list[SearchedModification]:
    """Parse MSFragger fixed modifications string into ProForma-like format.

    Input format: ``mass,residue_description,active,num_sites`` entries separated by ``; ``.
    Example: ``57.02146,C (cysteine),true,-1``
    """
    results: list[str] = []
    for entry in raw.split("; "):
        parts = entry.strip().split(",", 3)
        if len(parts) < 3:
            continue
        mass_str, residue_desc, active = parts[0].strip(), parts[1].strip(), parts[2].strip()
        if active != "true":
            continue
        mass = number(mass_str, _SOFTWARE, "msfragger.table.fix-mods")
        if abs(mass) < _MASS_TOLERANCE:
            continue
        residue_match = re.match(r"^([A-Z])\s*\(", residue_desc)
        if residue_match:
            residue = residue_match.group(1)
        elif "N-Term" in residue_desc:
            residue = "Protein N-term" if "Protein" in residue_desc else "N-term"
        elif "C-Term" in residue_desc:
            residue = "Protein C-term" if "Protein" in residue_desc else "C-term"
        else:
            residue = residue_desc
        residue_letter = residue_match.group(1) if residue_match else None
        results.append(f"{residue}[{_lookup_mod_name(mass, mass_str, residue_letter)}]")
    return modifications(results, ModType.fixed)


def _parse_variable_mods(raw: str) -> list[SearchedModification]:
    """Parse MSFragger variable modifications string into ProForma-like format.

    Input format: ``mass,residue,active,max_occurrences`` entries separated by ``; ``.
    A site is a residue letter, or ``n``/``c`` (peptide N/C-term) or ``[``/``]`` (protein
    N/C-term) followed by a residue or ``^``/``*`` (any residue): ``[^``, ``nQnC``, ``c^``.
    """
    results: list[str] = []
    for entry in raw.split("; "):
        parts = entry.strip().split(",", 3)
        if len(parts) < 3:
            continue
        mass_str, residue_field, active = parts[0].strip(), parts[1].strip(), parts[2].strip()
        if active != "true":
            continue
        mass = number(mass_str, _SOFTWARE, "msfragger.table.var-mods")
        if abs(mass) < _MASS_TOLERANCE:
            continue
        tokens = _SITE_RE.findall(residue_field)
        if "".join(prefix + residue for prefix, residue in tokens) != residue_field:
            results.append(f"{residue_field}[{_lookup_mod_name(mass, mass_str)}]")
            continue
        for prefix, residue in tokens:
            if residue in "^*":
                results.append(f"{_TERMINUS[prefix]}[{_lookup_mod_name(mass, mass_str)}]")
                continue
            mod_name = _lookup_mod_name(mass, mass_str, residue)
            site = f"{_TERMINUS[prefix]} {residue}" if prefix else residue
            results.append(f"{site}[{mod_name}]")
    return modifications(results, ModType.variable)


def _parse_lines(lines: list[str], sep: str = "=") -> list[Parameter]:
    """Parse FragPipe ``key=value # comment`` style lines."""
    out: list[Parameter] = []
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "#" in line:
            parts = line.split("#")
            param, comment = parts[0].strip(), parts[1].strip()
        else:
            param, comment = line, None
        kv = param.split(sep, maxsplit=1)
        if len(kv) == 1:
            out.append(Parameter(kv[0].strip(), None, comment))
            continue
        out.append(Parameter(kv[0].strip(), kv[1].strip(), comment))
    return out


def _parse_phi_report_filters(cmd: str) -> tuple[float, float, float]:
    """Read PSM/peptide/protein FDR triplet from a ``phi-report.filter`` value."""
    default = 0.01
    patterns = {
        "psm": r"--psm\s+(\d+\.\d+)",
        "peptide": r"--pep\s+(\d+\.\d+)",
        "protein": r"--prot\s+(\d+\.\d+)",
    }
    psm_match = re.search(patterns["psm"], cmd)
    peptide_match = re.search(patterns["peptide"], cmd)
    protein_match = re.search(patterns["protein"], cmd)
    return (
        float(psm_match.group(1)) if psm_match else default,
        float(peptide_match.group(1)) if peptide_match else default,
        float(protein_match.group(1)) if protein_match else default,
    )


def _tool_versions(lines: list[str]) -> dict[str, str]:
    """Read every ``# <tool> version <version>`` line, the first one of each tool."""
    versions: dict[str, str] = {}
    for line in lines:
        match = _VERSION_LINE.match(line.strip())
        if match is None or match.group("version").lower() in _NOT_INSTALLED:
            continue
        versions.setdefault(match.group("tool"), match.group("version"))
    return versions


def _read_workflow(
    content: str,
) -> ParsedWorkflow:
    lines = content.splitlines()
    if not lines:
        raise ParamsError("empty file; not a FragPipe workflow")
    header = lines[0][1:].strip()  # leading '#'
    msfragger_version: str | None = None
    fragpipe_version: str | None = None
    diann_version: str | None = None
    for line in lines[1:]:
        if line.startswith("# MSFragger version"):
            msfragger_version = line.split(" ")[-1].strip()
        elif line.startswith("fragpipe-config.bin-msfragger"):
            path = line.split("=")[-1].strip()
            filename = path.replace("\\", "/").rsplit("/", 1)[-1]
            match = re.search(_VERSION_NO_PATTERN, filename)
            if match:
                msfragger_version = match.group(1)
        if line.startswith("# FragPipe version"):
            fragpipe_version = line.split(" ")[-1].strip()
        elif line.startswith("# DIA-NN version"):
            diann_version = line.removeprefix("# DIA-NN version").strip()
        elif line.startswith(("fragpipe-config.bin-diann", "fragpipe.config.bin-diann")):
            executable = re.sub(
                r"/+",
                "/",
                line.split("=", maxsplit=1)[-1].replace("\\", "/"),
            )
            match = _DIANN_PATH_VERSION.search(executable)
            if match:
                diann_version = match.group(1).replace("_", " ")
    return ParsedWorkflow(
        header=header,
        msfragger_version=msfragger_version,
        fragpipe_version=fragpipe_version,
        diann_version=diann_version,
        tool_versions=_tool_versions(lines),
        records=_parse_lines(lines),
    )


def _resolve_enzyme(primary: str, secondary: str) -> str:
    """Combine the two MSFragger enzyme slots and canonicalize trypsin variants."""
    enzyme = primary
    if secondary != "null":
        enzyme = f"{enzyme}|{secondary}"
    if enzyme == "stricttrypsin":
        return "Trypsin/P"
    if enzyme == "trypsin":
        return "Trypsin"
    return enzyme


def _tolerances(values: WorkflowValues) -> Tolerances:
    """Read MSFragger's precursor and fragment tolerances.

    MSFragger states the precursor range as independent lower and upper bounds, which
    ``symmetric_tolerance`` reduces to the half-width the schema stores — rejecting a genuinely
    asymmetric range rather than silently keeping one side.
    """
    precursor = symmetric_tolerance(
        values.number("msfragger.precursor_mass_lower"),
        values.number("msfragger.precursor_mass_upper"),
        "ppm" if values.integer("msfragger.precursor_mass_units") else "Da",
    )
    fragment = MassTolerance(
        mode="absolute",
        value=values.number("msfragger.fragment_mass_tolerance"),
        unit=tolerance_unit("ppm" if values.integer("msfragger.fragment_mass_units") else "Da"),
    )
    return Tolerances(precursor=precursor, fragment=fragment)


def _workflow_values(records: list[Parameter]) -> WorkflowValues:
    """Narrow parsed workflow records to named text values once."""
    return WorkflowValues(
        {record.name: record.value for record in records if record.value is not None}
    )


def _legacy_fragpipe_version(header: str) -> str | None:
    """Read a FragPipe version from a legacy workflow header."""
    match = re.match(r"FragPipe \((\d+\.\d+.*)\)", header)
    return match.group(1) if match else None


def _workflow_identification(values: WorkflowValues, uses_diann: bool) -> IdentificationFdrs:
    """Read the FDR thresholds of the workflow's active identification stage."""
    if uses_diann:
        q_value = values.number("diann.q-value")
        return IdentificationFdrs(psm=q_value, peptide=None, protein=q_value)
    psm, peptide, protein = _parse_phi_report_filters(values["phi-report.filter"])
    return IdentificationFdrs(
        psm=psm,
        peptide=peptide,
        protein=protein,
    )


def _workflow_quantification(values: WorkflowValues, uses_diann: bool) -> Quantification | None:
    """Read the workflow's quantification stage, or ``None`` when it declares none."""
    if values["quantitation.run-label-free-quant"] == "true":
        return Quantification(match_between_runs=bool(values.integer("ionquant.mbr")), method=None)
    if not uses_diann:
        return None
    options = values.get("diann.fragpipe.cmd-opts", values.get("diann.cmd-opts", ""))
    strategy = values.integer("diann.quantification-strategy")
    if strategy not in _DIANN_QUANT:
        raise ParamsError(
            f"FragPipe diann.quantification-strategy must be one of {sorted(_DIANN_QUANT)}, "
            f"not {strategy}"
        )
    return Quantification(
        match_between_runs="--reanalyse" in options,
        method=_DIANN_QUANT[strategy],
    )


def _diann_options_normalization(options: str) -> str:
    """Name the normalization DIA-NN applies with these command-line options."""
    return diann_normalization(token.removeprefix("--") for token in options.split())


def _workflow_normalization(values: WorkflowValues, uses_diann: bool) -> str | None:
    """Name the normalization of the quantification stage, or ``None`` when none is declared."""
    if values["quantitation.run-label-free-quant"] == "true":
        return normalization_switch(values["ionquant.normalization"] != "0")
    if not uses_diann:
        return None
    return _diann_options_normalization(
        values.get("diann.fragpipe.cmd-opts", values.get("diann.cmd-opts", ""))
    )


def _workflow_charge_range(values: WorkflowValues) -> ChargeRange:
    """Read the precursor-charge bounds, which the workflow states only when overridden."""
    if values["msfragger.override_charge"] != "true":
        return ChargeRange(minimum=1, maximum=None)
    minimum = values.integer("msfragger.misc.fragger.precursor-charge-lo")
    maximum = values.integer("msfragger.misc.fragger.precursor-charge-hi")
    if minimum < 1 or maximum < 1:
        raise ParamsError(
            f"FragPipe precursor charges must be at least 1, not {minimum} to {maximum}"
        )
    return ChargeRange(minimum=minimum, maximum=maximum)


def _legacy_settings(
    workflow: ParsedWorkflow, values: WorkflowValues, msfragger: Tolerances
) -> RunSettings:
    """Read a FragPipe 24 or earlier workflow: MSFragger, then IonQuant or DIA-NN."""
    uses_diann = values["diann.run-dia-nn"] == "true"
    fdrs = _workflow_identification(values, uses_diann)
    quantification = _workflow_quantification(values, uses_diann)
    charge_range = _workflow_charge_range(values)
    digest_mass_lo = values.number("msfragger.misc.fragger.digest-mass-lo")
    digest_mass_hi = values.number("msfragger.misc.fragger.digest-mass-hi")
    protein_inference = (
        f"ProteinProphet: {values['protein-prophet.cmd-opts']}"
        if values["protein-prophet.run-protein-prophet"] == "true"
        else None
    )
    return RunSettings(
        software_version=workflow.fragpipe_version or _legacy_fragpipe_version(workflow.header),
        search_engine="MSFragger",
        search_engine_version=workflow.msfragger_version,
        quantification_software="DIA-NN" if uses_diann else None,
        quantification_software_version=workflow.diann_version if uses_diann else None,
        acquisition_method="unknown",
        counts_missed_cleavages=True,
        tolerances=msfragger,
        fdrs=fdrs,
        quantification=quantification,
        precursors=PrecursorRange(
            min_charge=charge_range.minimum,
            max_charge=charge_range.maximum,
            # The lightest peptide at the highest charge, which needs an upper charge bound.
            min_mz=(
                None if charge_range.maximum is None else digest_mass_lo / charge_range.maximum
            ),
            # The heaviest peptide at the lowest charge, which is always known.
            max_mz=digest_mass_hi / charge_range.minimum,
        ),
        min_fragment_mz=None,
        protein_inference=protein_inference,
        abundance_normalization=_workflow_normalization(values, uses_diann),
        predictors_library=None,
    )


def _ppm(value: float | None) -> MassTolerance | None:
    """A tolerance stated as a half-width in ppm, or ``None`` where none is stated."""
    return None if value is None else MassTolerance(mode="absolute", value=value, unit="ppm")


def _version_numbers(version: str | None) -> tuple[int, ...] | None:
    """The leading numbers of a version such as ``1.8.2 beta 8``, or ``None`` without any."""
    match = re.match(r"\d+(?:\.\d+)*", version.strip()) if version else None
    return None if match is None else tuple(int(part) for part in match.group(0).split("."))


def _chosen_label(value: str | None, labels: dict[int, str]) -> str | None:
    """The label of a drop-down entry FragPipe writes by index; other text is kept."""
    if value is None or not value.isdigit():
        return value
    return labels.get(int(value), value)


def _option_arguments(options: str) -> list[str]:
    """Split a ``cmd-opts`` value into the arguments the tool receives.

    Whitespace separates the arguments; quotes group text and are dropped, and a backslash
    is kept, as in a Windows path. A quote left open splits at whitespace alone.
    """
    lexer = shlex.shlex(options, posix=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    lexer.escape = ""
    try:
        return list(lexer)
    except ValueError:
        return options.split()


def _option_values(options: str, flag: str, *, allow_equals: bool) -> list[str]:
    """The values a ``cmd-opts`` value gives ``flag``, in order.

    ``allow_equals`` also reads ``--flag=value``, for a tool that accepts that form.
    """
    arguments = _option_arguments(options)
    found: list[str] = []
    for position, argument in enumerate(arguments):
        if argument == flag and position + 1 < len(arguments):
            found.append(arguments[position + 1])
        elif allow_equals and argument.startswith(f"{flag}="):
            found.append(argument.partition("=")[2])
    return found


def _diann_mass_accuracy(options: str, flag: str) -> MassTolerance:
    """The mass accuracy ``diann.cmd-opts`` sets with ``flag``, else DIA-NN's calibration."""
    match = re.search(rf"(?:^|\s){re.escape(flag)}(?:\s+|=)(\d*\.?\d+)(?!\S)", options)
    if match is None:
        return automatic_tolerance()
    return MassTolerance(mode="absolute", value=float(match.group(1)), unit="ppm")


def _protein_prophet(values: WorkflowValues) -> str | None:
    """Describe a FragPipe 25 workflow's ProteinProphet run, or ``None`` without one.

    ProteinProphet runs from the Validation tab, which FragPipe switches off
    (``run-validation-tab=false``) when MSFragger does not run, as with a predicted library.
    """
    validation_runs = values.get("run-validation-tab", "true").strip().lower() != "false"
    if validation_runs and values.is_true("protein-prophet.run-protein-prophet"):
        return f"ProteinProphet: {values.get('protein-prophet.cmd-opts', '')}"
    return None


def _counts_missed_cleavages(values: WorkflowValues) -> bool:
    """Whether MSFragger counts missed cleavages for the workflow's first enzyme."""
    return (
        values.get("msfragger.num_enzyme_termini", "").strip() != _NONSPECIFIC_TERMINI
        and values.get("msfragger.search_enzyme_name_1", "").strip().lower()
        not in _NON_CLEAVING_ENZYMES
        and values.get("msfragger.search_enzyme_cut_1", "").strip() != _NON_CLEAVING_CUT
    )


def _msfragger_precursors(values: WorkflowValues) -> PrecursorRange:
    """The precursors MSFragger searches in DDA data, in the FragPipe 25 layout.

    MSFragger takes each precursor's charge from the scan unless the workflow overrides the
    range, so only an overridden range states an upper bound.
    """
    override = values.is_true("msfragger.override_charge")
    return PrecursorRange(
        min_charge=values.charge("msfragger.misc.fragger.precursor-charge-lo") if override else 1,
        max_charge=values.charge("msfragger.misc.fragger.precursor-charge-hi")
        if override
        else None,
        min_mz=values.optional_number("msfragger.misc.fragger.precursor-mz-lo"),
        max_mz=values.optional_number("msfragger.misc.fragger.precursor-mz-hi"),
    )


def _msfragger_dia_precursors(values: WorkflowValues) -> PrecursorRange:
    """The precursors MSFragger-DIA searches to build an empirical library.

    DIA MS2 scans carry no precursor charge, so MSFragger-DIA searches the workflow's charge
    range whatever ``msfragger.override_charge`` says.
    """
    return PrecursorRange(
        min_charge=values.charge("msfragger.misc.fragger.precursor-charge-lo"),
        max_charge=values.charge("msfragger.misc.fragger.precursor-charge-hi"),
        min_mz=values.optional_number("msfragger.misc.fragger.precursor-mz-lo"),
        max_mz=values.optional_number("msfragger.misc.fragger.precursor-mz-hi"),
    )


def _fragcast_min_fragment_mz(values: WorkflowValues) -> float | None:
    """The lowest fragment m/z of a library FragCast predicts, where the workflow sets it.

    FragPipe passes ``pred-spec-lib.cmd-opts`` to FragCast after MSBooster's flags, so a
    ``--min-frag-mz`` there replaces MSBooster's value, which the workflow does not state.
    FragCast refuses ``--min-frag-mz=<m/z>`` and has no option for a highest fragment m/z.
    A prediction server takes none of these options.
    """
    if values.is_true("fragpipe-config.use-prediction-server"):
        return None
    stated = _option_values(
        values.get("pred-spec-lib.cmd-opts", ""), "--min-frag-mz", allow_equals=False
    )
    try:
        minimum = float(stated[-1]) if stated else None
    except ValueError:
        return None
    return minimum if minimum is not None and math.isfinite(minimum) else None


def _library(values: WorkflowValues, user_library: str | None) -> Library:
    """Tell which spectral library a FragPipe 25 DIA stage searches and what it holds.

    A user library comes from outside the workflow, which states none of its ranges. A
    predicted library holds the charges and m/z range it was predicted for, and an empirical
    one those MSFragger-DIA searched.
    """
    if user_library is not None:
        return Library(
            source=_LIBRARY_USER,
            built_by_msfragger=False,
            precursors=PrecursorRange(min_charge=None, max_charge=None, min_mz=None, max_mz=None),
            min_fragment_mz=None,
        )
    if values.is_true("pred-spec-lib.run-pred-spec-lib"):
        fine_tuned = values.is_true("transfer-learning.run-transfer-learning")
        return Library(
            source=_LIBRARY_TRANSFER_LEARNING if fine_tuned else _LIBRARY_PREDICTED,
            built_by_msfragger=False,
            precursors=PrecursorRange(
                min_charge=values.charge("pred-spec-lib.min-charge"),
                max_charge=values.charge("pred-spec-lib.max-charge"),
                min_mz=values.optional_number("pred-spec-lib.min-precursor-mz"),
                max_mz=values.optional_number("pred-spec-lib.max-precursor-mz"),
            ),
            min_fragment_mz=_fragcast_min_fragment_mz(values),
        )
    if values.is_true("speclibgen.run-speclibgen"):
        return Library(
            source=_LIBRARY_EMPIRICAL,
            built_by_msfragger=True,
            precursors=_msfragger_dia_precursors(values),
            min_fragment_mz=None,
        )
    return Library(
        source=None,
        built_by_msfragger=False,
        precursors=_msfragger_precursors(values),
        min_fragment_mz=None,
    )


def _software_version(workflow: ParsedWorkflow, values: WorkflowValues) -> str | None:
    """The FragPipe version of a FragPipe 25 layout: the header's, else the template's."""
    return (
        workflow.tool_versions.get("FragPipe")
        or workflow.tool_versions.get("FragPipePlus")
        or _legacy_fragpipe_version(workflow.header)
        or values.text("workflow.saved-with-ver")
    )


def _dia_engine(workflow: ParsedWorkflow, values: WorkflowValues) -> DiaEngine | None:
    """The engine of a FragPipe 25 workflow's DIA quantification, or ``None`` for DDA.

    ``fragdia.run-fragdia`` is on in every built-in workflow, DDA ones included, so an
    engine's switch counts only with ``dia.run-dia-quant``.
    """
    if not values.is_true("dia.run-dia-quant"):
        return None
    if values.is_true("diann.run-diann"):
        return DiannEngine(values, workflow.tool_versions.get("DIA-NN"))
    if values.is_true("fragdia.run-fragdia"):
        return FragDiaEngine(values, workflow.tool_versions.get("FragDIA"))
    return None


def _dda_settings(
    workflow: ParsedWorkflow, values: WorkflowValues, msfragger: Tolerances
) -> RunSettings:
    """Read a FragPipe 25 DDA workflow: MSFragger, Philosopher, then IonQuant."""
    normalization = values.text("ionquant.normalization")
    quantification = (
        Quantification(match_between_runs=values.switch("ionquant.mbr"), method=None)
        if values.is_true("quantitation.run-label-free-quant")
        else None
    )
    return RunSettings(
        software_version=_software_version(workflow, values),
        search_engine="MSFragger",
        search_engine_version=workflow.msfragger_version,
        quantification_software=None,
        quantification_software_version=None,
        acquisition_method="unknown",
        counts_missed_cleavages=_counts_missed_cleavages(values),
        tolerances=msfragger,
        fdrs=IdentificationFdrs(
            psm=values.fdr("phi-report.psm-fdr"),
            peptide=values.fdr("phi-report.pep-fdr"),
            protein=values.fdr("phi-report.prot-fdr"),
        ),
        quantification=quantification,
        precursors=_msfragger_precursors(values),
        min_fragment_mz=None,
        protein_inference=_protein_prophet(values),
        abundance_normalization=(
            None if normalization is None else normalization_switch(normalization != "0")
        ),
        predictors_library=None,
    )


def _dia_settings(
    workflow: ParsedWorkflow, values: WorkflowValues, engine: DiaEngine
) -> RunSettings:
    """Read a FragPipe 25 DIA workflow, whose engine searches a spectral library.

    MSFragger searches the DIA data itself only to build an empirical library; with any
    other library the engine is the search engine.
    """
    library = _library(values, engine.user_library())
    return RunSettings(
        software_version=_software_version(workflow, values),
        search_engine="MSFragger" if library.built_by_msfragger else engine.name,
        search_engine_version=(
            workflow.msfragger_version if library.built_by_msfragger else engine.version
        ),
        quantification_software=engine.result_software,
        quantification_software_version=(
            None if engine.result_software is None else engine.version
        ),
        acquisition_method="DIA",
        counts_missed_cleavages=_counts_missed_cleavages(values),
        tolerances=engine.tolerances(),
        fdrs=engine.fdrs(),
        quantification=engine.quantification(),
        precursors=library.precursors,
        min_fragment_mz=library.min_fragment_mz,
        protein_inference=engine.protein_inference(library),
        abundance_normalization=engine.normalization(),
        predictors_library=library.source,
    )


def _run_settings(
    workflow: ParsedWorkflow, values: WorkflowValues, msfragger: Tolerances
) -> RunSettings:
    """Read the stages that ran, in the layout the workflow is written in."""
    if "diann.run-dia-nn" in values.entries:
        return _legacy_settings(workflow, values, msfragger)
    engine = _dia_engine(workflow, values)
    if engine is None:
        return _dda_settings(workflow, values, msfragger)
    return _dia_settings(workflow, values, engine)


def extract_params(source: Path | IO[bytes] | IO[str] | BytesIO) -> Parameters:
    """Parse a FragPipe ``.workflow`` file into :class:`Parameters`.

    Mirrors ``proteobench.io.params.fragger.extract_params``. Narrows workflow
    entries to strings once, then passes exact values to independent derivations.

    Raises:
        ParamsError: The file is no FragPipe workflow, lacks an entry this parser reads, or
            holds a value of the wrong kind, such as text where FragPipe writes a number.
    """
    content = read_text(source)
    workflow = _read_workflow(content)
    values = _workflow_values(workflow.records)

    run = _run_settings(workflow, values, _tolerances(values))
    missed_cleavages = values.integer("msfragger.allowed_missed_cleavage_1")
    quantification = run.quantification
    return Parameters(
        software_name="FragPipe",
        software_version=run.software_version,
        quantification_software=run.quantification_software,
        quantification_software_version=run.quantification_software_version,
        acquisition_method=run.acquisition_method,
        search_engine=run.search_engine,
        search_engine_version=run.search_engine_version,
        enzyme=_resolve_enzyme(
            values["msfragger.search_enzyme_name_1"],
            values["msfragger.search_enzyme_name_2"],
        ),
        allowed_miscleavages=missed_cleavages if run.counts_missed_cleavages else None,
        semi_enzymatic=values["msfragger.num_enzyme_termini"] != "2",
        fixed_mods=_parse_fixed_mods(values["msfragger.table.fix-mods"]),
        variable_mods=_parse_variable_mods(values["msfragger.table.var-mods"]),
        max_mods=values.integer("msfragger.max_variable_mods_per_peptide"),
        min_peptide_length=values.integer("msfragger.digest_min_length"),
        max_peptide_length=values.integer("msfragger.digest_max_length"),
        precursor_mass_tolerance=run.tolerances.precursor,
        fragment_mass_tolerance=run.tolerances.fragment,
        ident_fdr_psm=run.fdrs.psm,
        ident_fdr_peptide=run.fdrs.peptide,
        ident_fdr_protein=run.fdrs.protein,
        protein_inference=run.protein_inference,
        enable_match_between_runs=(
            None if quantification is None else quantification.match_between_runs
        ),
        quantification_method=None if quantification is None else quantification.method,
        min_precursor_charge=run.precursors.min_charge,
        max_precursor_charge=run.precursors.max_charge,
        min_precursor_mz=run.precursors.min_mz,
        max_precursor_mz=run.precursors.max_mz,
        min_fragment_mz=run.min_fragment_mz,
        abundance_normalization_ions=run.abundance_normalization,
        predictors_library=run.predictors_library,
    )
