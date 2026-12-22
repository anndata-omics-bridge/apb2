"""Modification sites and termini each vendor parser writes, as ProteoBench #1067 fixed them.

Each case rewrites one modification line of a checked-in fixture and parses it through the
vendor's public ``extract_params``.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from apb2.parserV2.search_parameters.model import Parameters
from apb2.parserV2.vendor_params.parsers import (
    alphadia,
    diann,
    fragpipe,
    i2masschroq,
    metamorpheus,
    sage,
    wombat,
)
from apb2.parserV2.vendor_params.parsers.shared.common import homogenize_paren_mods
from apb2.parserV2.vendor_params.parsers.shared.unimod import UNIMOD_REGISTRY, UnimodMatch

PARAMS = Path(__file__).resolve().parent / "params"
DATA = Path(__file__).resolve().parents[1] / "data"


def _variable_mods(params: Parameters) -> list[str]:
    return [mod.name for mod in params.variable_mods]


def _rewritten(path: Path, old: str, new: str) -> io.StringIO:
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, f"{old!r} is not unique in {path.name}"
    return io.StringIO(text.replace(old, new))


@pytest.mark.parametrize(
    ("residue", "mass", "name"),
    [
        ("Q", -17.026549, "Gln->pyro-Glu"),
        ("C", -17.026549, "Ammonia-loss"),
        ("E", -18.010565, "Glu->pyro-Glu"),
        ("M", -131.040485, "Met-loss"),
    ],
)
def test_find_by_mass_prefers_the_residue_entry(residue: str, mass: float, name: str) -> None:
    match = UNIMOD_REGISTRY.find_by_mass(mass, residue=residue)
    assert isinstance(match, UnimodMatch)
    assert match.entry.name == name


def test_any_terminus_is_the_peptide_terminus() -> None:
    assert homogenize_paren_mods("Acetyl (Any N-term)", {}) == ["N-term[Acetyl]"]


def test_fragpipe_terminus_codes() -> None:
    source = _rewritten(
        PARAMS / "fragpipe.workflow",
        "-17.0265,nQnC,false,1; -18.0106,nE,false,1;",
        "-17.0265,nQnC,true,1; -18.0106,nE,true,1;",
    )
    assert _variable_mods(fragpipe.extract_params(source)) == [
        "M[Oxidation]",
        "Protein N-term[Acetyl]",
        "N-term Q[Gln->pyro-Glu]",
        "N-term C[Ammonia-loss]",
        "N-term E[Glu->pyro-Glu]",
    ]


@pytest.mark.parametrize(
    ("site", "expected"),
    [("*n", "Protein N-term[Acetyl]"), ("n", "N-term[Acetyl]"), ("K", "K[Acetyl]")],
)
def test_diann_log_sites(site: str, expected: str) -> None:
    source = _rewritten(
        PARAMS / "DIA-NN_cfg_directq.txt",
        "UniMod:1 with mass delta 42.0106 at *n",
        f"UniMod:1 with mass delta 42.0106 at {site}",
    )
    assert _variable_mods(diann.extract_params(source)) == ["M[Oxidation]", expected]


def test_sage_terminus_and_residue() -> None:
    source = _rewritten(
        PARAMS / "sage_parameterfile.json",
        '"variable_mods": {',
        '"variable_mods": {"^C": [-17.026549], "[": [42.0], "[M": [-131.0405],',
    )
    assert _variable_mods(sage.extract_params(source))[:3] == [
        "N-term C[Ammonia-loss]",
        "Protein N-term[Acetyl]",
        "Protein N-term M[Met-loss]",
    ]


def test_alphadia_residue_on_terminus() -> None:
    source = _rewritten(
        PARAMS / "alphadia_1.10.3.log.txt",
        "Oxidation@M;Acetyl@Protein_N-term",
        "Acetyl@Protein_N-term;Gln->pyro-Glu@Q^Any_N-term",
    )
    assert _variable_mods(alphadia.extract_params(source)) == [
        "Protein N-term[Acetyl]",
        "N-term Q[Gln->pyro-Glu]",
    ]


def test_metamorpheus_places_mzlib_terminal_mods() -> None:
    source = _rewritten(
        PARAMS / "metamorpheus_search_task_config.toml",
        "Common Biological\\tAcetylation on X",
        "Common Biological\\tAcetylation on X\\t\\tCommon Artifact\\tAmmonia loss on C",
    )
    params = metamorpheus.extract_params(source, PARAMS / "metamorpheus_version_result.txt")
    assert _variable_mods(params) == [
        "M[Oxidation]",
        "Protein N-term[Acetyl]",
        "N-term C[Ammonia-loss]",
    ]


def test_wombat_keeps_a_site_list_together() -> None:
    source = _rewritten(
        PARAMS / "wombat_params.yaml",
        "variable_mods: Acetyl of Protein N-term,Oxidation of M",
        "variable_mods: Phospho of S,T,Y,Oxidation of M",
    )
    assert _variable_mods(wombat.extract_params(source)) == [
        "S[Phospho]",
        "T[Phospho]",
        "Y[Phospho]",
        "M[Oxidation]",
    ]


def test_i2masschroq_quick_mods() -> None:
    params = i2masschroq.extract_params(DATA / "i2masschroq" / "param_0..txt")
    assert _variable_mods(params) == [
        "M[Oxidation]",
        "Protein N-term[Acetyl]",
        "N-term Q[Gln->pyro-Glu]",
        "N-term E[Glu->pyro-Glu]",
    ]


def test_i2masschroq_xtandem_bracket_is_the_peptide_terminus() -> None:
    source = _rewritten(
        DATA / "i2masschroq" / "param_0..txt",
        "residue, potential modification mass\t15.99491@M",
        "residue, potential modification mass\t15.99491@M,42.01056@[",
    )
    assert _variable_mods(i2masschroq.extract_params(source))[:2] == [
        "M[Oxidation]",
        "N-term[Acetyl]",
    ]
