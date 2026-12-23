"""MaxQuant XML parser equivalence tests."""

from __future__ import annotations

import io
import re
from pathlib import Path

import pytest

from apb2.api import ConversionError, ParamsError, ParseRuleCompiler
from apb2.parserV2.compile import GRAMMAR_HINT, ParameterFile
from apb2.parserV2.vendor_params.parsers.maxquant import extract_params
from parserV2.fixtures import committed_sample
from parserV2.vendor_params import proteobench_params

PROTEOBENCH_PARAMS = Path(__file__).resolve().parent / "params"

CASES = [
    ("mqpar1.5.3.30_MBR.xml", "mqpar1.5.3.30_MBR_sel.json"),
    ("mqpar1.5.3.30_noMBR.xml", "mqpar1.5.3.30_noMBR_sel.json"),
    ("mqpar_MQ1.6.3.3_MBR.xml", "mqpar_MQ1.6.3.3_MBR_sel.json"),
    ("mqpar_MQ2.1.3.0_noMBR.xml", "mqpar_MQ2.1.3.0_noMBR_sel.json"),
    ("mqpar_mq2.6.2.0_1mc_MBR.xml", "mqpar_mq2.6.2.0_1mc_MBR_sel.json"),
    # maxDIA writes <variableModificationsFirstSearch> as an empty element pair, the second
    # spelling of "no entries declared" that the empty-modification tests below cover.
    ("mqpar_maxdia.xml", "mqpar_maxdia_sel.json"),
]


@pytest.mark.parametrize(("xml_name", "expected_name"), CASES)
def test_maxquant_matches_proteobench(xml_name: str, expected_name: str) -> None:
    xml_path = PROTEOBENCH_PARAMS / xml_name
    expected_path = PROTEOBENCH_PARAMS / expected_name
    if not xml_path.exists() or not expected_path.exists():
        pytest.skip("ProteoBench fixture missing")
    expected = proteobench_params.expected_json(expected_path)
    params = extract_params(xml_path)

    fields = [
        "software_name",
        "software_version",
        "search_engine",
        "ident_fdr_psm",
        "ident_fdr_protein",
        "enable_match_between_runs",
        "precursor_mass_tolerance",
        "fragment_mass_tolerance",
        "enzyme",
        "semi_enzymatic",
        "allowed_miscleavages",
        "min_peptide_length",
        "fixed_mods",
        "variable_mods",
        "max_mods",
        "max_precursor_charge",
    ]
    mismatches = proteobench_params.compare(params, expected, fields)
    assert not mismatches, "; ".join(mismatches)


_BASE_MQPAR = "mqpar1.5.3.30_MBR.xml"

# MaxQuant writes an unused modification list either self-closed or as an empty element pair.
# Both spellings appear in real files; mqpar_maxdia.xml uses the second for
# variableModificationsFirstSearch.
EMPTY_SPELLINGS = [
    "<{field} />",
    "<{field}>\n</{field}>",
]


def _mqpar_with_empty(field: str, spelling: str) -> io.StringIO:
    """Rewrite the base mqpar so one list declares no entries."""
    source = (PROTEOBENCH_PARAMS / _BASE_MQPAR).read_text(encoding="utf-8")
    replaced, count = re.subn(
        rf"<{field}>.*?</{field}>",
        spelling.format(field=field),
        source,
        count=1,
        flags=re.DOTALL,
    )
    assert count == 1, f"base mqpar does not contain a populated <{field}>"
    return io.StringIO(replaced)


@pytest.mark.parametrize("spelling", EMPTY_SPELLINGS)
def test_empty_variable_modifications_parse_as_none_declared(spelling: str) -> None:
    if not (PROTEOBENCH_PARAMS / _BASE_MQPAR).exists():
        pytest.skip("ProteoBench fixture missing")

    params = extract_params(_mqpar_with_empty("variableModifications", spelling))

    assert params.variable_mods == []
    assert [mod.source for mod in params.fixed_mods] == ["C[Carbamidomethyl]"]


@pytest.mark.parametrize("spelling", EMPTY_SPELLINGS)
def test_empty_fixed_modifications_parse_as_none_declared(spelling: str) -> None:
    if not (PROTEOBENCH_PARAMS / _BASE_MQPAR).exists():
        pytest.skip("ProteoBench fixture missing")

    params = extract_params(_mqpar_with_empty("fixedModifications", spelling))

    assert params.fixed_mods == []
    assert [mod.source for mod in params.variable_mods] == [
        "M[Oxidation]",
        "Protein N-term[Acetyl]",
    ]


@pytest.mark.parametrize("spelling", EMPTY_SPELLINGS)
def test_empty_enzymes_parse_as_missing(spelling: str) -> None:
    if not (PROTEOBENCH_PARAMS / _BASE_MQPAR).exists():
        pytest.skip("ProteoBench fixture missing")

    params = extract_params(_mqpar_with_empty("enzymes", spelling))

    assert params.enzyme is None


def _mqpar_with(field: str, replacement: str) -> io.StringIO:
    """Rewrite the base mqpar so one populated element becomes ``replacement``."""
    source = (PROTEOBENCH_PARAMS / _BASE_MQPAR).read_text(encoding="utf-8")
    replaced, count = re.subn(
        rf"<{field}>.*?</{field}>", replacement, source, count=1, flags=re.DOTALL
    )
    assert count == 1, f"base mqpar does not contain a populated <{field}>"
    return io.StringIO(replaced)


@pytest.mark.parametrize(
    ("field", "replacement", "message"),
    [
        ("maxMissedCleavages", "", "no maxMissedCleavages field"),
        ("enzymes", "", "no enzymes field"),
        ("fixedModifications", "", "no fixedModifications field"),
        ("msmsParamsArray", "", "msmsParamsArray must be a list"),
        ("peptideFdr", "<peptideFdr>abc</peptideFdr>", "peptideFdr must be a number"),
        (
            "maxMissedCleavages",
            "<maxMissedCleavages>two</maxMissedCleavages>",
            "maxMissedCleavages must be a whole number",
        ),
    ],
)
def test_a_missing_or_malformed_field_is_a_params_error(
    field: str, replacement: str, message: str
) -> None:
    """An input error, not a KeyError, TypeError or ValueError escaping the parser."""
    with pytest.raises(ParamsError, match=message):
        extract_params(_mqpar_with(field, replacement))


def test_a_truncated_file_is_a_params_error() -> None:
    source = (PROTEOBENCH_PARAMS / _BASE_MQPAR).read_text(encoding="utf-8")

    with pytest.raises(ParamsError, match=r"not a MaxQuant mqpar\.xml"):
        extract_params(io.StringIO(source[: len(source) // 2]))


def test_a_missing_fragmentation_entry_is_named() -> None:
    with pytest.raises(ParamsError, match="msmsParamsArray has no CID2 entry"):
        extract_params(PROTEOBENCH_PARAMS / _BASE_MQPAR, ms2frac="CID2")


def test_conversion_reports_a_malformed_mqpar_as_a_conversion_error(tmp_path: Path) -> None:
    mqpar = tmp_path / "mqpar.xml"
    mqpar.write_text(_mqpar_with("maxMissedCleavages", "").getvalue(), encoding="utf-8")

    with pytest.raises(ConversionError, match="no maxMissedCleavages field"):
        ParameterFile.read(mqpar, "maxquant", "")


@pytest.mark.parametrize(("software", "hinted"), [(None, True), ("maxquant", False)])
def test_the_grammar_hint_appears_only_when_the_grammar_was_guessed(
    tmp_path: Path, software: str | None, hinted: bool
) -> None:
    data = committed_sample("maxquant_peptides")
    assert data is not None
    mqpar = tmp_path / "mqpar.xml"
    mqpar.write_text(_mqpar_with("maxMissedCleavages", "").getvalue(), encoding="utf-8")

    with pytest.raises(ConversionError) as raised:
        ParseRuleCompiler.detect(data, mqpar, software=software)

    assert "no maxMissedCleavages field" in str(raised.value)
    assert (GRAMMAR_HINT in str(raised.value)) is hinted


def test_maxquant_scored_intensity_is_not_normalized() -> None:
    """evidence.txt Intensity, the primary layer, is untouched by MaxLFQ normalization."""
    params = extract_params(PROTEOBENCH_PARAMS / "mqpar_MQ2.1.3.0_noMBR.xml")

    assert params.abundance_normalization_ions == "No normalization"
