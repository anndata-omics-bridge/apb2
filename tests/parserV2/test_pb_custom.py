"""ProteoBench's Custom quantification and entrapment tables need no search parameters."""

from __future__ import annotations

import csv
from pathlib import Path

import anndata
import numpy as np
import pytest

from apb2.api import ParseRuleCompiler
from apb2.cli.app import ConvertCliOptions, convert
from apb2.parserV2.detect_document import RuleUnavailableError
from parserV2.fixtures import committed_sample


def _sample() -> Path:
    source = committed_sample("pb_custom")
    assert source is not None
    return source


def test_pb_custom_hint_selects_parameter_free_packaged_rule() -> None:
    compiler = ParseRuleCompiler.detect(_sample(), None, ("peptidoform_ion",), software="pb_custom")

    assert compiler.detection.software == "pbcustom"
    assert compiler.detection.version is None
    assert len(compiler.detection.levels) == 1
    assert compiler.detection.levels[0].document.software_name == "pb_custom"
    with pytest.raises(ValueError, match="no vendor parameter file"):
        _ = compiler.parameters


def test_pb_custom_cli_conversion_without_params(tmp_path: Path) -> None:
    output = tmp_path / "converted"

    assert (
        convert(
            _sample(), "peptidoform_ion", ConvertCliOptions(software="pb_custom", output=output)
        )
        == 0
    )

    result = anndata.read_h5ad(tmp_path / "converted.h5ad")
    assert result.shape == (6, 8493)
    quantities = np.asarray(result.X)
    assert np.isfinite(quantities).any()
    assert np.isnan(quantities).any()
    assert result.var["ProForma_ion"].str.endswith("/2").any()
    assert result.var["Proteins"].str.contains("P52292").any()


def test_parameter_free_packaged_rules_require_a_matching_software_hint() -> None:
    with pytest.raises(RuleUnavailableError, match="requires --software"):
        ParseRuleCompiler.detect(_sample(), None)
    with pytest.raises(RuleUnavailableError, match=r"candidate vendors.*maxquant"):
        ParseRuleCompiler.detect(_sample(), None, software="maxquant")


def test_custom_entrapment_reads_the_tab_delimited_proteobench_csv() -> None:
    source = committed_sample("pb_custom_entrapment")
    assert source is not None
    with source.open(encoding="utf-8") as handle:
        expected = {
            f"{row['Sequence']}/{row['Charge']}": float(row["Q-Value"])
            for row in csv.DictReader(handle, delimiter="\t")
        }
    parsed = (
        ParseRuleCompiler.detect(source, None, software="pb_custom_entrapment").compile().parse()
    )
    ion = parsed.levels["peptidoform_ion"]
    assert ion.obs.frame.height == 1
    assert ion.var.frame.height == len(expected) == 301
    values = ion.layers["Q_Value"].wide().to_series().to_list()
    assert dict(zip(ion.var.frame["ProForma_ion"].to_list(), values, strict=True)) == expected


def test_custom_entrapment_preserves_global_q_values_and_ion_identity(tmp_path: Path) -> None:
    data = tmp_path / "custom.tsv"
    data.write_text(
        "Peptide\tSequence\tCharge\tQ-Value\n"
        "MPEPK\tM[Oxidation]PEPK\t2\t0.01\n"
        "MPEPK\tM[Oxidation]PEPK\t3\t0\n"
        "MPEPK\tM[Oxidation]PEPK\t2\t0.002\n"
        "MPEPK\tMPEPK\t2\t0.03\n",
        encoding="utf-8",
    )
    parsed = ParseRuleCompiler.from_software(data, "pb_custom_entrapment").compile().parse()
    ion = parsed.levels["peptidoform_ion"]
    assert ion.primary_layer_name == "Q_Value"
    assert set(ion.layers) == {"Q_Value"}
    assert "abundance" not in ion.layers["Q_Value"].semantic_roles
    assert ion.var.frame["ProForma_peptide"].to_list() == ["MPEPK"] * 3
    values = ion.layers["Q_Value"].wide().to_series().to_list()
    by_ion = dict(zip(ion.var.frame["ProForma_ion"].to_list(), values, strict=True))
    assert by_ion == {"M[Oxidation]PEPK/2": 0.002, "M[Oxidation]PEPK/3": 0.0, "MPEPK/2": 0.03}


def test_custom_entrapment_and_quantification_reject_each_others_tables(tmp_path: Path) -> None:
    sample = committed_sample("pb_custom_entrapment")
    assert sample is not None
    data = tmp_path / "entrapment.tsv"
    data.write_bytes(sample.read_bytes())
    with pytest.raises(RuleUnavailableError):
        ParseRuleCompiler.from_software(data, "pb_custom")
    with pytest.raises(RuleUnavailableError):
        ParseRuleCompiler.from_software(_sample(), "pb_custom_entrapment")
