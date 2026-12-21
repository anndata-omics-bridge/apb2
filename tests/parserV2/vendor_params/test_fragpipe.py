"""FragPipe workflow-file parser equivalence tests."""

from __future__ import annotations

from io import BytesIO, StringIO
from pathlib import Path

import pytest

from apb2.parserV2.vendor_params.parsers.fragpipe import extract_params
from apb2.parserV2.vendor_params.parsers.shared.errors import ParamsError
from parserV2.vendor_params import proteobench_params

PROTEOBENCH_PARAMS = Path(__file__).resolve().parent / "params"

CASES = [
    "fragpipe.workflow",
    "fragpipe_older.workflow",
    "fragpipe_win_paths.workflow",
    "fragpipe_v22.workflow",
    "fragpipe_fdr_test.workflow",
    "fragpipe-version.workflow",
    "fragpipe_v23_noMBR.workflow",
]


@pytest.mark.parametrize("workflow_name", CASES)
def test_fragpipe_matches_proteobench(workflow_name: str) -> None:
    workflow = PROTEOBENCH_PARAMS / workflow_name
    expected_csv = PROTEOBENCH_PARAMS / f"{Path(workflow_name).stem}_extracted_params.csv"
    if not workflow.exists() or not expected_csv.exists():
        pytest.skip("ProteoBench fixture missing")
    params = extract_params(workflow)
    expected = proteobench_params.expected_csv(expected_csv)

    fields = [
        "software_name",
        "software_version",
        "search_engine",
        "search_engine_version",
        "enzyme",
        "semi_enzymatic",
        "allowed_miscleavages",
        "fixed_mods",
        "variable_mods",
        "max_mods",
        "min_peptide_length",
        "max_peptide_length",
        "precursor_mass_tolerance",
        "fragment_mass_tolerance",
        "ident_fdr_psm",
        "ident_fdr_protein",
        "enable_match_between_runs",
        "min_precursor_charge",
        "protein_inference",
        "abundance_normalization_ions",
    ]
    mismatches = proteobench_params.compare(params, expected, fields)
    assert not mismatches, f"{workflow_name}: " + "; ".join(mismatches)


def test_fragpipe_exposes_embedded_diann_quantification_version() -> None:
    params = extract_params(PROTEOBENCH_PARAMS / "fragpipe.workflow")

    assert params.software_name == "FragPipe"
    assert params.software_version == "23.0"
    assert params.quantification_software == "DIA-NN"
    assert params.quantification_software_version == "1.8.2 beta 8"


def test_fragpipe_without_diann_quantification_has_no_embedded_quantifier() -> None:
    params = extract_params(PROTEOBENCH_PARAMS / "fragpipe_v23_noMBR.workflow")

    assert params.quantification_software is None
    assert params.quantification_software_version is None


def test_fragpipe_reads_diann_version_from_legacy_executable_path() -> None:
    workflow = (PROTEOBENCH_PARAMS / "fragpipe.workflow").read_text(encoding="utf-8")
    workflow = workflow.replace("# DIA-NN version 1.8.2 beta 8\n", "").replace(
        "fragpipe-config.bin-diann=C\\:\\FragPipe\\FragPipe-23.0\\tools\\diann\\1.8.2_beta_8\\windows\\DiaNN.exe",
        "fragpipe-config.bin-diann=C\\:\\tools\\diann\\1.8.2_beta_8\\win\\DiaNN.exe",
    )

    parsed = extract_params(StringIO(workflow))
    assert parsed.quantification_software_version == "1.8.2 beta 8"


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("DIA-NN 1.8.1 (Data-Independent Acquisition by Neural Networks)\n", "lacks 'msfragger"),
        ("", "empty file"),
    ],
)
def test_a_file_that_is_no_workflow_is_a_params_error(content: str, message: str) -> None:
    """A DIA-NN log handed to the FragPipe parser is an input error, not a KeyError."""
    with pytest.raises(ParamsError, match=message):
        extract_params(StringIO(content))


def _workflow_with(changes: dict[str, str | None]) -> bytes:
    """The DIA-NN workflow with entries replaced; ``None`` drops one."""
    lines = (PROTEOBENCH_PARAMS / "fragpipe.workflow").read_text(encoding="utf-8").splitlines()
    for key, value in changes.items():
        rows = [index for index, line in enumerate(lines) if line.split("=", 1)[0] == key]
        assert len(rows) == 1, f"workflow does not hold one {key!r} entry"
        if value is None:
            del lines[rows[0]]
        else:
            lines[rows[0]] = f"{key}={value}"
    return "\n".join(lines).encode()


@pytest.mark.parametrize(
    ("content", "message"),
    [
        pytest.param(
            _workflow_with({"msfragger.digest_min_length": None}),
            "lacks 'msfragger.digest_min_length'",
            id="missing minimum length",
        ),
        pytest.param(
            _workflow_with({"diann.q-value": None}),
            "lacks 'diann.q-value'",
            id="missing DIA-NN q-value",
        ),
        pytest.param(
            _workflow_with({"msfragger.precursor_mass_lower": "abc"}),
            "msfragger.precursor_mass_lower must be a number",
            id="text precursor bound",
        ),
        pytest.param(
            _workflow_with({"msfragger.precursor_mass_units": "ppm"}),
            "msfragger.precursor_mass_units must be a whole number",
            id="text precursor unit",
        ),
        pytest.param(
            _workflow_with({"msfragger.allowed_missed_cleavage_1": "two"}),
            "msfragger.allowed_missed_cleavage_1 must be a whole number",
            id="text missed cleavages",
        ),
        pytest.param(
            _workflow_with({"msfragger.misc.fragger.digest-mass-lo": "low"}),
            "digest-mass-lo must be a number",
            id="text digest mass",
        ),
        pytest.param(
            _workflow_with({"diann.q-value": "strict"}),
            "diann.q-value must be a number",
            id="text DIA-NN q-value",
        ),
        pytest.param(
            _workflow_with({"msfragger.table.fix-mods": "heavy,C (cysteine),true,-1"}),
            "msfragger.table.fix-mods must be a number",
            id="text fixed modification mass",
        ),
        pytest.param(
            _workflow_with({"msfragger.table.var-mods": "heavy,M,true,1"}),
            "msfragger.table.var-mods must be a number",
            id="text variable modification mass",
        ),
        pytest.param(
            _workflow_with({"diann.quantification-strategy": "7"}),
            "diann.quantification-strategy must be one of",
            id="unknown quantification strategy",
        ),
        pytest.param(
            _workflow_with({"quantitation.run-label-free-quant": "true", "ionquant.mbr": "yes"}),
            "ionquant.mbr must be a whole number",
            id="text IonQuant MBR",
        ),
        pytest.param(
            _workflow_with(
                {
                    "msfragger.override_charge": "true",
                    "msfragger.misc.fragger.precursor-charge-lo": "0",
                }
            ),
            "precursor charges must be at least 1",
            id="charge zero",
        ),
        pytest.param(
            (PROTEOBENCH_PARAMS / "DIANN_1.7.16.log.txt").read_bytes(),
            "lacks 'msfragger",
            id="DIA-NN log",
        ),
        pytest.param(b"\x1f\x8b\x08\x00\xff\xfe\x00", "must be UTF-8 text", id="binary bytes"),
    ],
)
def test_a_missing_or_malformed_field_is_a_params_error(content: bytes, message: str) -> None:
    """An input error, not a ValueError, KeyError or ZeroDivisionError escaping the parser."""
    with pytest.raises(ParamsError, match=message):
        extract_params(BytesIO(content))
