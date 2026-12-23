"""AlphaDIA run-log parameter parsing."""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from apb2.parserV2.vendor_params.parsers.alphadia import extract_params
from apb2.parserV2.vendor_params.parsers.shared.errors import ParamsError

PARAMS_DIR = Path(__file__).resolve().parent / "params"
FIXTURE = PARAMS_DIR / "alphadia_1.10.3.log.txt"


def test_extracts_the_config_tree_from_the_run_log() -> None:
    params = extract_params(FIXTURE)

    assert params.software_name == "AlphaDIA"
    assert params.software_version == "1.10.3"
    assert params.acquisition_method == "DIA"
    assert params.enzyme == "Trypsin/P"
    assert params.allowed_miscleavages == 1
    assert params.min_peptide_length == 6
    assert params.max_peptide_length == 30
    assert params.min_precursor_charge == 1
    assert params.max_precursor_charge == 4
    assert params.max_mods == 1
    assert params.enable_match_between_runs is False
    assert params.quantification_method == "DirectLFQ"
    assert params.predictors_library == "AlphaPeptDeep"


def test_software_version_is_the_banner_not_the_config_schema_version() -> None:
    """The config tree also carries a bare ``version: 1`` key.

    Reading ``version`` by key alone yields the schema version, so the software
    version must be anchored on the startup ``PROGRESS:`` banner.
    """
    assert extract_params(FIXTURE).software_version == "1.10.3"


def test_overridden_entries_take_the_applied_value_not_the_default() -> None:
    """``enzyme: trypsin/p [user defined, default: trypsin]`` applied trypsin/p."""
    params = extract_params(FIXTURE)

    assert params.enzyme == "Trypsin/P"
    assert params.max_mods == 1  # "1 [user defined, default: 2]"


def test_tolerances_are_read_as_ppm() -> None:
    params = extract_params(FIXTURE)

    assert params.precursor_mass_tolerance is not None
    assert params.precursor_mass_tolerance.value == 10.0
    assert params.precursor_mass_tolerance.unit == "ppm"
    assert params.fragment_mass_tolerance is not None
    assert params.fragment_mass_tolerance.value == 15.0


def test_fdr_populates_psm_and_protein() -> None:
    params = extract_params(FIXTURE)

    assert params.ident_fdr_psm is not None
    assert params.ident_fdr_psm == pytest.approx(0.01)
    assert params.ident_fdr_protein is not None
    assert params.ident_fdr_protein == pytest.approx(0.01)


def test_modifications_render_in_proforma_like_notation() -> None:
    params = extract_params(FIXTURE)

    assert [m.name for m in params.fixed_mods] == ["C[Carbamidomethyl]"]
    assert [m.name for m in params.variable_mods] == [
        "M[Oxidation]",
        "Protein N-term[Acetyl]",
    ]


def test_a_zero_tolerance_records_automatic_calibration(tmp_path: Path) -> None:
    """AlphaDIA writes ``0`` when it calibrated the tolerance from the data."""
    log = tmp_path / "log.txt"
    log.write_text(
        "0:00:00.0 PROGRESS: version: 1.12.1\n"
        "0:00:00.1 INFO: │   ├──target_ms1_tolerance: 0\n"
        "0:00:00.1 INFO: │   ├──target_ms2_tolerance: 0\n",
        encoding="utf-8",
    )

    params = extract_params(log)

    assert params.precursor_mass_tolerance is not None
    assert params.precursor_mass_tolerance.mode == "automatic"
    assert params.precursor_mass_tolerance.value is None


def test_a_malformed_tolerance_is_not_reclassified_as_missing(tmp_path: Path) -> None:
    log = tmp_path / "log.txt"
    log.write_text(
        "0:00:00.0 PROGRESS: version: 1.12.1\n"
        "0:00:00.1 INFO: │   ├──target_ms1_tolerance: not-a-number\n",
        encoding="utf-8",
    )

    with pytest.raises(ParamsError, match="must be numeric"):
        extract_params(log)


def test_a_non_alphadia_file_raises_params_error(tmp_path: Path) -> None:
    other = tmp_path / "not-alphadia.txt"
    other.write_text("some other vendor's parameter file\nkey: value\n", encoding="utf-8")

    with pytest.raises(ParamsError, match="not an AlphaDIA run log"):
        extract_params(other)


def _log_with(old: str, new: str) -> bytes:
    """The committed AlphaDIA run log with ``old`` replaced by ``new``."""
    text = FIXTURE.read_text(encoding="utf-8")
    assert old in text, f"{FIXTURE.name} does not contain {old!r}"
    return text.replace(old, new).encode("utf-8")


@pytest.mark.parametrize(
    ("source", "message"),
    [
        pytest.param(
            _log_with("missed_cleavages: 1", "missed_cleavages: one"),
            "AlphaDIA missed_cleavages must be a whole number, not 'one'",
            id="missed_cleavages: one",
        ),
        pytest.param(
            _log_with("fdr: 0.01", "fdr: low"),
            "AlphaDIA fdr must be a number, not 'low'",
            id="fdr: low",
        ),
        pytest.param(
            _log_with("target_ms1_tolerance: 10", "target_ms1_tolerance: ten"),
            "AlphaDIA ppm tolerance must be numeric, got 'ten'",
            id="target_ms1_tolerance: ten",
        ),
        pytest.param(
            _log_with("max_var_mod_num: 1", "max_var_mod_num: inf"),
            "AlphaDIA max_var_mod_num must be a whole number, not 'inf'",
            id="max_var_mod_num: inf",
        ),
        pytest.param(
            _log_with("max_var_mod_num: 1", "max_var_mod_num: nan"),
            "AlphaDIA max_var_mod_num must be a whole number, not 'nan'",
            id="max_var_mod_num: nan",
        ),
        pytest.param(
            _log_with("missed_cleavages: 1", "missed_cleavages: 1.7"),
            "AlphaDIA missed_cleavages must be a whole number, not '1.7'",
            id="missed_cleavages: 1.7",
        ),
        pytest.param(
            _log_with("- 6 [user defined", "- 6.5 [user defined"),
            "AlphaDIA precursor_len must be a whole number, not '6.5'",
            id="precursor_len bound 6.5",
        ),
        pytest.param(
            _log_with("mbr_step_enabled: False", "mbr_step_enabled: maybe"),
            "AlphaDIA mbr_step_enabled must be True or False, not 'maybe'",
            id="mbr_step_enabled: maybe",
        ),
        pytest.param(b"\x1f\x8b\x08\x00\xff\xfe", "must be UTF-8 text", id="binary bytes"),
    ],
)
def test_a_missing_or_malformed_field_is_a_params_error(source: bytes, message: str) -> None:
    """An input error, not a ValueError or OverflowError escaping the parser."""
    with pytest.raises(ParamsError, match=message):
        extract_params(io.BytesIO(source))


def test_a_whole_number_written_as_a_decimal_is_read() -> None:
    """``1.0`` missed cleavages is one; only a fraction is an error."""
    params = extract_params(io.BytesIO(_log_with("missed_cleavages: 1", "missed_cleavages: 1.0")))
    assert params.allowed_miscleavages == 1


@pytest.mark.parametrize(
    ("replace", "expected"),
    [
        (None, "DirectLFQ"),
        (
            ("normalize_lfq: True", "normalize_lfq: False [user defined, default: True]"),
            "No normalization",
        ),
        (
            ("normalize_lfq: True", "normalize_lfq: False\nnormalization_method: quantselect"),
            "quantselect",
        ),
    ],
    ids=["directlfq normalized", "switched off", "not a directLFQ method"],
)
def test_the_directlfq_normalization_switch_is_reported(
    replace: tuple[str, str] | None, expected: str
) -> None:
    text = FIXTURE.read_text(encoding="utf-8")
    if replace is not None:
        assert replace[0] in text
        text = text.replace(replace[0], replace[1])

    assert extract_params(io.StringIO(text)).abundance_normalization_ions == expected
