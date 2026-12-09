"""i2MassChroQ writes ProForma with PSI-MOD accessions; APB's peptidoform carries Unimod ones."""

from __future__ import annotations

import re
from pathlib import Path

import polars as pl

from apb2.cli.conversion import convert_all_from_packaged_rules
from apb2.parserV2.parse_quant.io.formats import read_parsed_levels
from parserV2.fixtures import DATA_DIR

CANONICAL = {
    "PEPTIDEK": "PEPTIDEK",
    "PEPM[MOD:00719]TC[MOD:00397]IDEK": "PEPM[UNIMOD:35]TC[UNIMOD:4]IDEK",
    "NIELAVM[MOD:00425]R": "NIELAVM[UNIMOD:35]R",
    "[MOD:00408]-M[MOD:00425]PEPTIDEK": "[UNIMOD:1]-M[UNIMOD:35]PEPTIDEK",
    "[42]-MPEPTIDER": "[UNIMOD:1]-MPEPTIDER",
    "A[MOD:00394]SPEPTIDEK": "[UNIMOD:1]-ASPEPTIDEK",
    "M[MOD:00394][MOD:00425]PEPTIDER": "[UNIMOD:1]-M[UNIMOD:35]PEPTIDER",
    "Q[MOD:01160]PEPTIDER": "[UNIMOD:385]-QPEPTIDER",
    "C[MOD:00397][MOD:01160]PEPTIDEK": "[UNIMOD:385]-C[UNIMOD:4]PEPTIDEK",
    "E[MOD:00704]PEPTIDEK": "[UNIMOD:23]-EPEPTIDEK",
}
"""The vendor's ProForma and APB's: modifications on the first residue become N-terminal."""


def test_i2masschroq_psi_mod_accessions_become_unimod_accessions(tmp_path: Path) -> None:
    proforma = list(CANONICAL)
    data = tmp_path / "i2masschroq.tsv"
    pl.DataFrame(
        {
            "rawfile": ["run_A.mzML"] * len(proforma),
            "sequence": [re.sub(r"\[[^\]]*\]-?", "", s) for s in proforma],
            "ProForma": proforma,
            "charge": [2] * len(proforma),
            "proteins": ["sp|P00001|TEST_HUMAN"] * len(proforma),
            "area": [100.0 * (index + 1) for index in range(len(proforma))],
        }
    ).write_csv(data, separator="\t")
    target = tmp_path / "converted.parquet"
    convert_all_from_packaged_rules(
        data=data,
        output=target,
        parameters_path=DATA_DIR / "i2masschroq" / "param_0..txt",
        software="i2masschroq",
        checks="standard",
    )

    var = read_parsed_levels(target).levels["peptidoform_ion"].var.frame
    assert dict(zip(var["ProForma"], var["ProForma_peptidoform"], strict=True)) == CANONICAL
    assert var["ProForma_ion"].to_list() == [f"{s}/2" for s in var["ProForma_peptidoform"]]
    assert (
        dict(zip(var["ProForma"], var["ProForma_peptide"], strict=True))[
            "C[MOD:00397][MOD:01160]PEPTIDEK"
        ]
        == "CPEPTIDEK"
    )
