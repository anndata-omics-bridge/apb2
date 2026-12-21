"""Equivalence tests for YAML-based parameter parsers (AlphaPept, WOMBAT-P)."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pytest

from apb2.api import ParamsError
from apb2.parserV2.search_parameters.model import Parameters
from apb2.parserV2.vendor_params.parsers.alphapept import extract_params as alphapept_extract
from apb2.parserV2.vendor_params.parsers.wombat import extract_params as wombat_extract
from parserV2.vendor_params import proteobench_params

PROTEOBENCH_PARAMS = Path(__file__).resolve().parent / "params"
# Other vendors' parameter files, which are no YAML document.
DIANN_LOG = (PROTEOBENCH_PARAMS / "DIANN_1.7.16.log.txt").read_bytes()
SPECTRONAUT_SETTINGS = (PROTEOBENCH_PARAMS / "Spectronaut_dynamic.txt").read_bytes()

COMMON_FIELDS = [
    "software_name",
    "software_version",
    "search_engine",
    "enzyme",
    "allowed_miscleavages",
    "max_mods",
    "min_peptide_length",
    "max_peptide_length",
    "min_precursor_charge",
    "max_precursor_charge",
    "precursor_mass_tolerance",
    "fragment_mass_tolerance",
    "enable_match_between_runs",
]


def _compare(params: Parameters, csv: Path, extra: tuple[str, ...] = ()) -> None:
    expected = proteobench_params.expected_csv(csv)
    mismatches = proteobench_params.compare(params, expected, COMMON_FIELDS + list(extra))
    assert not mismatches, "; ".join(mismatches)


@pytest.mark.parametrize(
    "yaml_name",
    ["alphapept_0.4.9.yaml", "alphapept_0.4.9_unnormalized.yaml"],
)
def test_alphapept_matches_proteobench(yaml_name: str) -> None:
    yaml_path = PROTEOBENCH_PARAMS / yaml_name
    csv_path = yaml_path.with_suffix(".csv")
    if not yaml_path.exists():
        pytest.skip("ProteoBench fixture missing")
    params = alphapept_extract(yaml_path)
    _compare(
        params,
        csv_path,
        extra=(
            "ident_fdr_psm",
            "ident_fdr_protein",
            "fixed_mods",
            "variable_mods",
            "abundance_normalization_ions",
        ),
    )


def test_wombat_matches_proteobench() -> None:
    yaml_path = PROTEOBENCH_PARAMS / "wombat_params.yaml"
    csv_path = PROTEOBENCH_PARAMS / "wombat_params.csv"
    if not yaml_path.exists():
        pytest.skip("ProteoBench fixture missing")
    params = wombat_extract(yaml_path)
    _compare(
        params,
        csv_path,
        extra=(
            "ident_fdr_psm",
            "ident_fdr_peptide",
            "ident_fdr_protein",
            "fixed_mods",
            "variable_mods",
            "abundance_normalization_ions",
        ),
    )


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        pytest.param(DIANN_LOG, "AlphaPept YAML parameter file", id="DIA-NN log"),
        pytest.param(
            SPECTRONAUT_SETTINGS, "AlphaPept YAML parameter file", id="Spectronaut settings"
        ),
        pytest.param(bytes(range(256)), "must be UTF-8 text", id="binary"),
    ],
)
def test_an_alphapept_file_of_another_format_is_a_params_error(
    payload: bytes, message: str
) -> None:
    """An input error, not a YAML ScannerError escaping the parser."""
    with pytest.raises(ParamsError, match=message):
        alphapept_extract(BytesIO(payload))


def _wombat_with(setting: str, replacement: str) -> bytes:
    """Rewrite the committed WOMBAT-P YAML so one setting line becomes ``replacement``."""
    source = (PROTEOBENCH_PARAMS / "wombat_params.yaml").read_text(encoding="utf-8")
    assert source.count(setting) == 1, f"wombat_params.yaml does not state {setting!r} once"
    return source.replace(setting, replacement).encode()


_WOMBAT_TOLERANCE = "precursor_mass_tolerance: 20 ppm"


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        pytest.param(DIANN_LOG, "WOMBAT-P YAML parameter file", id="DIA-NN log"),
        pytest.param(
            SPECTRONAUT_SETTINGS, "WOMBAT-P YAML parameter file", id="Spectronaut settings"
        ),
        pytest.param(
            _wombat_with(_WOMBAT_TOLERANCE, "precursor_mass_tolerance: wide"),
            "could not read mass tolerance",
            id="tolerance text",
        ),
        pytest.param(
            _wombat_with(_WOMBAT_TOLERANCE, "precursor_mass_tolerance: 20 kg"),
            "must be ppm or Da",
            id="tolerance unit",
        ),
        pytest.param(bytes(range(256)), "must be UTF-8 text", id="binary"),
    ],
)
def test_a_malformed_wombat_file_is_a_params_error(payload: bytes, message: str) -> None:
    """An input error, not a YAML ScannerError escaping the parser."""
    with pytest.raises(ParamsError, match=message):
        wombat_extract(BytesIO(payload))
