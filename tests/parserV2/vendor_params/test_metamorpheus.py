"""MetaMorpheus parser equivalence tests."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pytest

from apb2.api import ParamsError
from apb2.parserV2.vendor_params.parsers.metamorpheus import extract_params
from parserV2.vendor_params import proteobench_params

PROTEOBENCH_PARAMS = Path(__file__).resolve().parent / "params"
TOML_FILE = PROTEOBENCH_PARAMS / "metamorpheus_search_task_config.toml"
VERSION_FILE = PROTEOBENCH_PARAMS / "metamorpheus_version_result.txt"
EXPECTED_CSV = PROTEOBENCH_PARAMS / "metamorpheus_parameters.csv"


@pytest.mark.skipif(not TOML_FILE.exists(), reason="ProteoBench fixture missing")
def test_metamorpheus_matches_proteobench() -> None:
    params = extract_params(TOML_FILE, VERSION_FILE)
    expected = proteobench_params.expected_csv(EXPECTED_CSV)
    fields = [
        "software_name",
        "software_version",
        "search_engine",
        "enzyme",
        "allowed_miscleavages",
        "fixed_mods",
        "variable_mods",
        "precursor_mass_tolerance",
        "fragment_mass_tolerance",
        "min_peptide_length",
        "max_peptide_length",
        "max_mods",
        "min_precursor_charge",
        "max_precursor_charge",
        "enable_match_between_runs",
        "quantification_method",
        "ident_fdr_psm",
        "abundance_normalization_ions",
    ]
    mismatches = proteobench_params.compare(params, expected, fields)
    assert not mismatches, "; ".join(mismatches)


@pytest.mark.skipif(not TOML_FILE.exists(), reason="ProteoBench fixture missing")
def test_metamorpheus_input_order_insensitive() -> None:
    direct = extract_params(TOML_FILE, VERSION_FILE)
    reversed_ = extract_params(VERSION_FILE, TOML_FILE)
    assert direct == reversed_


def _toml_with(setting: str, replacement: str) -> bytes:
    """Rewrite the committed search-task TOML so one setting line becomes ``replacement``."""
    source = TOML_FILE.read_text(encoding="utf-8")
    assert source.count(setting) == 1, f"the search-task TOML does not state {setting!r} once"
    return source.replace(setting, replacement).encode()


_TOML = TOML_FILE.read_bytes()
_VERSION = VERSION_FILE.read_bytes()
_PRECURSOR_TOLERANCE = 'PrecursorMassTolerance = "±10.0000 PPM"'


@pytest.mark.parametrize(
    ("first", "second", "message"),
    [
        pytest.param(
            _toml_with(_PRECURSOR_TOLERANCE, "PrecursorMassTolerance = ±10.0000 PPM"),
            _VERSION,
            "not a MetaMorpheus search-task TOML",
            id="broken TOML",
        ),
        pytest.param(_TOML, b"", "not a MetaMorpheus version report", id="empty version file"),
        pytest.param(
            _TOML,
            b"MetaMorpheus: version\n",
            "not a MetaMorpheus version report",
            id="short version file",
        ),
        pytest.param(
            _TOML,
            (PROTEOBENCH_PARAMS / "DIANN_1.7.16.log.txt").read_bytes(),
            "not a MetaMorpheus version report",
            id="DIA-NN log as version file",
        ),
        pytest.param(
            (PROTEOBENCH_PARAMS / "fragpipe.workflow").read_bytes(),
            _TOML,
            "not a MetaMorpheus version report",
            id="FragPipe workflow as version file",
        ),
        pytest.param(_VERSION, _VERSION, "one TOML file and one version", id="two version files"),
        pytest.param(_TOML, _TOML, "one TOML file and one version", id="two TOML files"),
        pytest.param(
            _toml_with(_PRECURSOR_TOLERANCE, 'PrecursorMassTolerance = "±ten PPM"'),
            _VERSION,
            "PrecursorMassTolerance must be a number",
            id="tolerance text",
        ),
        pytest.param(
            _toml_with(_PRECURSOR_TOLERANCE, 'PrecursorMassTolerance = "±10.0000"'),
            _VERSION,
            "PrecursorMassTolerance must be a value and a unit",
            id="tolerance without unit",
        ),
        pytest.param(
            _toml_with(_PRECURSOR_TOLERANCE, 'PrecursorMassTolerance = "±10 PPM extra"'),
            _VERSION,
            "PrecursorMassTolerance must be a value and a unit",
            id="tolerance with extra text",
        ),
    ],
)
def test_a_missing_or_malformed_field_is_a_params_error(
    first: bytes, second: bytes, message: str
) -> None:
    """An input error, not a ValueError or TOMLDecodeError escaping the parser."""
    with pytest.raises(ParamsError, match=message):
        extract_params(BytesIO(first), BytesIO(second))


_PROVIDED_PRECURSOR_INFO = "UseProvidedPrecursorInfo = true"


def test_charge_range_is_the_deconvolution_range_without_provided_precursor_info() -> None:
    """Only deconvolution assigns charges, so its bounds are the searched range."""
    toml = _toml_with(_PROVIDED_PRECURSOR_INFO, "UseProvidedPrecursorInfo = false")
    params = extract_params(BytesIO(toml), BytesIO(_VERSION))
    assert (params.min_precursor_charge, params.max_precursor_charge) == (1, 12)


def test_charge_range_is_not_parsed_when_provided_precursor_info_is_left_out() -> None:
    """MetaMorpheus defaults UseProvidedPrecursorInfo to true: the header charge is unbounded."""
    toml = _toml_with(_PROVIDED_PRECURSOR_INFO, "")
    params = extract_params(BytesIO(toml), BytesIO(_VERSION))
    assert (params.min_precursor_charge, params.max_precursor_charge) == (None, None)
