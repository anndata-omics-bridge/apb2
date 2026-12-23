"""Sage parser equivalence tests against ProteoBench fixtures."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from apb2.api import ParamsError
from apb2.parserV2.search_parameters.model import Parameters
from apb2.parserV2.vendor_params.parsers.sage import extract_params
from parserV2.vendor_params import proteobench_params

PROTEOBENCH_PARAMS = Path(__file__).resolve().parent / "params"
SAGE_PARAMETERFILE = PROTEOBENCH_PARAMS / "sage_parameterfile.json"
SAGE_PARAMETERFILE_CSV = PROTEOBENCH_PARAMS / "sage_parameterfile.csv"
SAGE_RESULTS = PROTEOBENCH_PARAMS / "sage_results.json"
SAGE_RESULTS_CSV = PROTEOBENCH_PARAMS / "sage_results.csv"
OTHER_VENDORS = Path(__file__).resolve().parents[1] / "data"


def _assert_matches_expected(params: Parameters, expected_csv: Path) -> None:
    expected = proteobench_params.expected_csv(expected_csv)
    fields_to_check = [
        "software_name",
        "software_version",
        "search_engine",
        "search_engine_version",
        "enzyme",
        "semi_enzymatic",
        "allowed_miscleavages",
        "min_peptide_length",
        "max_peptide_length",
        "max_mods",
        "min_precursor_charge",
        "max_precursor_charge",
        "precursor_mass_tolerance",
        "fragment_mass_tolerance",
        "enable_match_between_runs",
        "fixed_mods",
        "variable_mods",
        "abundance_normalization_ions",
    ]
    mismatches = proteobench_params.compare(params, expected, fields_to_check)
    assert not mismatches, "; ".join(mismatches)


@pytest.mark.skipif(not SAGE_PARAMETERFILE.exists(), reason="ProteoBench fixture missing")
def test_sage_parameterfile_matches_proteobench_csv() -> None:
    params = extract_params(SAGE_PARAMETERFILE)
    _assert_matches_expected(params, SAGE_PARAMETERFILE_CSV)


@pytest.mark.skipif(not SAGE_RESULTS.exists(), reason="ProteoBench fixture missing")
def test_sage_results_matches_proteobench_csv() -> None:
    params = extract_params(SAGE_RESULTS)
    _assert_matches_expected(params, SAGE_RESULTS_CSV)


def test_sage_accepts_filelike_object(tmp_path: Path) -> None:
    payload = b"""{
        "version": "0.14.6",
        "database": {
            "enzyme": {
                "missed_cleavages": 1, "min_len": 7, "max_len": 50,
                "cleave_at": "KR", "restrict": null, "c_terminal": true,
                "semi_enzymatic": null
            },
            "static_mods": {"C": 57.02146},
            "variable_mods": {"M": [15.9949]},
            "max_variable_mods": 3
        },
        "precursor_tol": {"ppm": [-20.0, 20.0]},
        "fragment_tol": {"ppm": [-20.0, 20.0]},
        "precursor_charge": [1, 7]
    }"""
    buf = io.BytesIO(payload)
    params = extract_params(buf)
    assert params.software_name == "Sage"
    assert params.software_version == "0.14.6"
    assert params.precursor_mass_tolerance is not None
    assert params.precursor_mass_tolerance.value == 20.0
    assert params.precursor_mass_tolerance.unit == "ppm"
    assert params.precursor_mass_tolerance.mode == "absolute"
    # A null `restrict` is no restriction, so cleavage happens after K and R regardless
    # of a following proline: Trypsin/P.
    assert params.enzyme == "Trypsin/P"


def test_sage_trypsin_p_when_restrict_missing() -> None:
    payload = b"""{
        "version": "0.14.6",
        "database": {
            "enzyme": {
                "missed_cleavages": 1, "min_len": 7, "max_len": 50,
                "cleave_at": "KR", "semi_enzymatic": null
            },
            "static_mods": {}, "variable_mods": {}, "max_variable_mods": 3
        },
        "precursor_tol": {"ppm": [-20.0, 20.0]},
        "fragment_tol": {"ppm": [-20.0, 20.0]},
        "precursor_charge": [1, 7]
    }"""
    params = extract_params(io.BytesIO(payload))
    assert params.enzyme == "Trypsin/P"


def test_sage_trypsin_with_p_restrict() -> None:
    payload = b"""{
        "version": "0.14.6",
        "database": {
            "enzyme": {
                "missed_cleavages": 1, "min_len": 7, "max_len": 50,
                "cleave_at": "KR", "restrict": "P",
                "semi_enzymatic": null
            },
            "static_mods": {}, "variable_mods": {}, "max_variable_mods": 3
        },
        "precursor_tol": {"ppm": [-20.0, 20.0]},
        "fragment_tol": {"ppm": [-20.0, 20.0]},
        "precursor_charge": [1, 7]
    }"""
    params = extract_params(io.BytesIO(payload))
    assert params.enzyme == "Trypsin"


def test_sage_semi_enzymatic_true() -> None:
    payload = b"""{
        "version": "0.14.6",
        "database": {
            "enzyme": {
                "missed_cleavages": 1, "min_len": 7, "max_len": 50,
                "cleave_at": "KR", "semi_enzymatic": true
            },
            "static_mods": {}, "variable_mods": {}, "max_variable_mods": 3
        },
        "precursor_tol": {"ppm": [-20.0, 20.0]},
        "fragment_tol": {"ppm": [-20.0, 20.0]},
        "precursor_charge": [1, 7]
    }"""
    params = extract_params(io.BytesIO(payload))
    assert params.semi_enzymatic is True


def _sage_with(key: str, replacement: str | None) -> bytes:
    """Rewrite the committed Sage file so the dotted ``key`` holds ``replacement`` (JSON text).

    ``None`` removes the key instead.
    """
    document = json.loads(SAGE_PARAMETERFILE.read_text(encoding="utf-8"))
    *parents, name = key.split(".")
    section = document
    for parent in parents:
        section = section[parent]
    if replacement is None:
        del section[name]
    else:
        section[name] = json.loads(replacement)
    return json.dumps(document).encode()


@pytest.mark.parametrize(
    ("payload", "error", "message"),
    [
        pytest.param(_sage_with("database", None), ValidationError, "database", id="no database"),
        pytest.param(_sage_with("version", None), ValidationError, "version", id="no version"),
        pytest.param(
            _sage_with("database.enzyme.missed_cleavages", None),
            ValidationError,
            r"database\.enzyme\.missed_cleavages",
            id="no missed_cleavages",
        ),
        pytest.param(
            _sage_with("database.enzyme.cleave_at", None),
            ValidationError,
            r"database\.enzyme\.cleave_at",
            id="no cleave_at",
        ),
        pytest.param(
            _sage_with("database.enzyme.max_len", None),
            ValidationError,
            r"database\.enzyme\.max_len",
            id="no max_len",
        ),
        pytest.param(
            _sage_with("precursor_tol", None),
            ValidationError,
            "precursor_tol",
            id="no precursor_tol",
        ),
        pytest.param(
            _sage_with("database.static_mods", None),
            ValidationError,
            r"database\.static_mods",
            id="no static_mods",
        ),
        pytest.param(
            _sage_with("precursor_charge", None),
            ValidationError,
            "precursor_charge",
            id="no precursor_charge",
        ),
        pytest.param(
            _sage_with("database.enzyme.min_len", '"seven"'),
            ValidationError,
            r"database\.enzyme\.min_len",
            id="min_len text",
        ),
        pytest.param(
            _sage_with("database.max_variable_mods", "null"),
            ValidationError,
            r"database\.max_variable_mods",
            id="max_variable_mods null",
        ),
        pytest.param(
            _sage_with("precursor_charge", "[2]"),
            ValidationError,
            "precursor_charge",
            id="one charge bound",
        ),
        pytest.param(
            _sage_with("precursor_tol", "{}"),
            ParamsError,
            "tolerance declares no unit",
            id="tolerance without unit",
        ),
        pytest.param(
            _sage_with("precursor_tol", '{"ppm": [-10.0, 20.0]}'),
            ParamsError,
            "asymmetric mass tolerance",
            id="asymmetric tolerance",
        ),
        pytest.param(
            _sage_with("precursor_tol", '{"kg": [-20.0, 20.0]}'),
            ParamsError,
            "must be ppm or Da",
            id="tolerance unit kg",
        ),
        pytest.param(_sage_with("quant", "null"), ValidationError, "quant", id="quant null"),
        pytest.param(b"[1, 2]", ValidationError, "valid dictionary", id="top-level list"),
        pytest.param(
            (OTHER_VENDORS / "quantms" / "param_1..yml").read_bytes(),
            ValidationError,
            "database",
            id="quantms params JSON",
        ),
        pytest.param(
            (OTHER_VENDORS / "msangel" / "param_0..json").read_bytes(),
            ValidationError,
            "database",
            id="MSAngel JSON",
        ),
        pytest.param(bytes(range(256)), ParamsError, "must be UTF-8 text", id="binary"),
    ],
)
def test_a_missing_or_malformed_field_is_a_params_error(
    payload: bytes, error: type[Exception], message: str
) -> None:
    """An input error, not a KeyError, TypeError, IndexError or AttributeError escaping."""
    with pytest.raises(error, match=message):
        extract_params(io.BytesIO(payload))
