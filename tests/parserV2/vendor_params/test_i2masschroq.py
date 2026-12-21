"""i2MassChroQ parameter exports: input errors are ``ParamsError``s."""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from apb2.parserV2.vendor_params.parsers.i2masschroq import extract_params
from apb2.parserV2.vendor_params.parsers.shared.errors import ParamsError

XTANDEM = Path(__file__).resolve().parents[1] / "data" / "i2masschroq" / "param_0..txt"
PROTEOBENCH_PARAMS = Path(__file__).resolve().parent / "params"

# A synthetic Sage export: the entries the Sage branch reads, nothing else.
SAGE = (
    "i2MassChroQ_VERSION\t9.9.9\n"
    "AnalysisSoftware_name\tSage\n"
    "sage_precursor_charge\t2 4\n"
    "sage_precursor_tol\t-10 10 ppm\n"
    "sage_fragment_tol\t-0.02 0.02 da\n"
    "sage_database_enzyme_missed_cleavages\t2\n"
    "sage_database_enzyme_min_len\t5\n"
    "sage_database_enzyme_max_len\t50\n"
    "sage_database_max_variable_mods\t2\n"
)


def _with(text: str, key: str, value: str | None) -> bytes:
    """Rewrite the one ``key<TAB>value`` line of an export; ``None`` drops it."""
    lines = text.splitlines()
    rows = [index for index, line in enumerate(lines) if line.partition("\t")[0] == key]
    assert len(rows) == 1, f"export does not hold one {key!r} line"
    if value is None:
        del lines[rows[0]]
    else:
        lines[rows[0]] = f"{key}\t{value}"
    return "\n".join(lines).encode()


def _xtandem_with(key: str, value: str | None) -> bytes:
    return _with(XTANDEM.read_text(encoding="utf-8"), key, value)


def _sage_with(key: str, value: str | None) -> bytes:
    return _with(SAGE, key, value)


def test_the_sage_excerpt_parses() -> None:
    """The error rows below each break one entry of an export that parses."""
    params = extract_params(io.StringIO(SAGE))

    assert (params.min_precursor_charge, params.max_precursor_charge) == (2, 4)
    assert params.min_peptide_length == 5


@pytest.mark.parametrize(
    ("content", "message"),
    [
        pytest.param(
            _xtandem_with("spectrum, parent monoisotopic mass error units", None),
            "lacks 'spectrum, parent monoisotopic mass error units'",
            id="missing precursor unit",
        ),
        pytest.param(
            _xtandem_with("spectrum, maximum parent charge", None),
            "lacks 'spectrum, maximum parent charge'",
            id="missing maximum charge",
        ),
        pytest.param(
            _xtandem_with("refine, maximum missed cleavage sites", None),
            "lacks 'refine, maximum missed cleavage sites'",
            id="missing missed cleavages",
        ),
        pytest.param(
            _xtandem_with("spectrum, fragment monoisotopic mass error", "abc"),
            "fragment monoisotopic mass error must be a number",
            id="text fragment tolerance",
        ),
        pytest.param(
            _xtandem_with("refine, maximum missed cleavage sites", "two"),
            "missed cleavage sites must be a whole number",
            id="text missed cleavages",
        ),
        pytest.param(
            _xtandem_with("psm_fdr", "high"),
            "psm_fdr must be a number",
            id="text PSM FDR",
        ),
        pytest.param(
            _sage_with("sage_database_enzyme_min_len", None),
            "lacks 'sage_database_enzyme_min_len'",
            id="Sage missing minimum length",
        ),
        pytest.param(
            _sage_with("sage_precursor_tol", None),
            "lacks 'sage_precursor_tol'",
            id="Sage missing precursor tolerance",
        ),
        pytest.param(
            _sage_with("sage_precursor_tol", "10 ppm"),
            "sage_precursor_tol must hold 3 space-separated values",
            id="Sage tolerance without bounds",
        ),
        pytest.param(
            _sage_with("sage_precursor_charge", "2"),
            "sage_precursor_charge must hold 2 space-separated values",
            id="Sage one charge",
        ),
        pytest.param(
            _sage_with("sage_precursor_charge", "2 four"),
            "sage_precursor_charge must be a whole number",
            id="Sage text charge",
        ),
        pytest.param(
            _sage_with("sage_fragment_tol", "-0.02 wide da"),
            "sage_fragment_tol must be a number",
            id="Sage text tolerance",
        ),
        pytest.param(
            _sage_with("sage_database_max_variable_mods", "2.5"),
            "sage_database_max_variable_mods must be a whole number",
            id="Sage decimal modification count",
        ),
        pytest.param(
            (PROTEOBENCH_PARAMS / "DIANN_1.7.16.log.txt").read_bytes(),
            "not an i2MassChroQ parameter file",
            id="DIA-NN log",
        ),
        pytest.param(b"\x1f\x8b\x08\x00\xff\xfe\x00", "must be UTF-8 text", id="binary bytes"),
    ],
)
def test_a_missing_or_malformed_field_is_a_params_error(content: bytes, message: str) -> None:
    """An input error, not a KeyError or ValueError escaping the parser."""
    with pytest.raises(ParamsError, match=message):
        extract_params(io.BytesIO(content))


@pytest.mark.parametrize(
    ("method", "expected"),
    [("median.RT", "median.RT"), ("no.norm", "No normalization")],
)
def test_the_mcqr_normalization_of_the_exported_area_is_reported(
    method: str, expected: str
) -> None:
    content = _xtandem_with("mcqr_normalization_method", method)

    assert extract_params(io.BytesIO(content)).abundance_normalization_ions == expected
