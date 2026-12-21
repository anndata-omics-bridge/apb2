"""Spectronaut parser equivalence tests."""

from __future__ import annotations

from io import BytesIO, StringIO
from pathlib import Path

import pytest

from apb2.parserV2.vendor_params.parsers.shared.errors import ParamsError
from apb2.parserV2.vendor_params.parsers.spectronaut import extract_params
from parserV2.fixtures import committed_params
from parserV2.vendor_params import proteobench_params

PROTEOBENCH_PARAMS = Path(__file__).resolve().parent / "params"

CASES = [
    "spectronaut_Experiment1_ExperimentSetupOverview_BGS_Factory_Settings.txt",
    "Spectronaut_dynamic.txt",
    "Spectronaut_static.txt",
    "Spectronaut_relative.txt",
]


@pytest.mark.parametrize("txt_name", CASES)
def test_spectronaut_matches_proteobench(txt_name: str) -> None:
    txt = PROTEOBENCH_PARAMS / txt_name
    csv = txt.with_suffix(".csv")
    if not txt.exists() or not csv.exists():
        pytest.skip("ProteoBench fixture missing")

    params = extract_params(txt)
    expected = proteobench_params.expected_csv(csv)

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
        "allowed_miscleavages",
        "min_peptide_length",
        "max_peptide_length",
        "fixed_mods",
        "variable_mods",
        "max_mods",
        "quantification_method",
        "protein_inference",
        "abundance_normalization_ions",
    ]
    mismatches = proteobench_params.compare(params, expected, fields)
    assert not mismatches, f"{txt_name}: " + "; ".join(mismatches)


@pytest.mark.parametrize(
    ("charge_block", "expected"),
    (
        ("Peptide Charge:\t3", (3, 3)),
        ("Peptide Charge:\tTrue\nMax Charge:\t5\nMin Charge:\t1", (1, 5)),
    ),
)
def test_spectronaut_reads_scalar_and_enabled_charge_ranges(
    charge_block: str,
    expected: tuple[int, int],
) -> None:
    template = (PROTEOBENCH_PARAMS / "Spectronaut_dynamic.txt").read_text(encoding="utf-8")
    source = template.replace("Peptide Charge:\tFalse", charge_block)

    params = extract_params(StringIO(source))

    assert (params.min_precursor_charge, params.max_precursor_charge) == expected


_BASE_SETTINGS = "Spectronaut_dynamic.txt"


def _settings_with(old: str, new: str, fixture: str = _BASE_SETTINGS) -> bytes:
    """A committed Spectronaut settings export with ``old`` replaced by ``new``."""
    text = (PROTEOBENCH_PARAMS / fixture).read_text(encoding="utf-8")
    assert old in text, f"{fixture} does not contain {old!r}"
    return text.replace(old, new).encode("utf-8")


@pytest.mark.parametrize(
    ("source", "message"),
    [
        pytest.param(
            _settings_with("Missed Cleavages:\t2", ""),
            "setting 'Missed Cleavages:' is missing",
            id="Missed Cleavages removed",
        ),
        pytest.param(
            _settings_with("Max Peptide Length:\t52", ""),
            "setting 'Max Peptide Length:' is missing",
            id="Max Peptide Length removed",
        ),
        pytest.param(
            _settings_with("Min Peptide Length:\t7", ""),
            "setting 'Min Peptide Length:' is missing",
            id="Min Peptide Length removed",
        ),
        pytest.param(
            _settings_with("Peptide Charge:\tFalse", "Peptide Charge:\tTrue"),
            "setting 'Min Charge:' is missing",
            id="Peptide Charge True without Min and Max Charge",
        ),
        pytest.param(
            _settings_with("Max Variable Modifications:\t5", "Max Variable Modifications:\tfive"),
            "Spectronaut Max Variable Modifications must be a whole number, not 'five'",
            id="Max Variable Modifications: five",
        ),
        pytest.param(
            _settings_with("Peptide Charge:\tFalse", "Peptide Charge:\tabc"),
            "Spectronaut Peptide Charge must be a whole number, not 'abc'",
            id="Peptide Charge: abc",
        ),
        pytest.param(
            _settings_with("Precursor Qvalue Cutoff:\t0.01", "Precursor Qvalue Cutoff:\tlow"),
            "Spectronaut Precursor Qvalue Cutoff must be a number, not 'low'",
            id="Precursor Qvalue Cutoff: low",
        ),
        pytest.param(
            _settings_with(
                "MS1 Tolerance (Th):\t5", "MS1 Tolerance (Th):\tabc", "Spectronaut_static.txt"
            ),
            r"Spectronaut MS1 Tolerance \(Th\) must be a number",
            id="TOF main search MS1 Tolerance (Th): abc",
        ),
        pytest.param(
            _settings_with("Vendor: Bruker", ""),
            "not a Spectronaut settings export: unknown vendor None",
            id="no Vendor lines",
        ),
        pytest.param(b"", "not a Spectronaut settings export", id="empty file"),
        pytest.param(
            (PROTEOBENCH_PARAMS / "fragpipe.workflow").read_bytes(),
            "not a Spectronaut settings export",
            id="FragPipe workflow",
        ),
        pytest.param(
            b"\n" + (PROTEOBENCH_PARAMS / _BASE_SETTINGS).read_bytes(),
            "first line must read 'Spectronaut <version>', not ''",
            id="leading blank line",
        ),
        pytest.param(
            _settings_with("Spectronaut 19.5.241126.62635", "Spectronaut"),
            "first line must read 'Spectronaut <version>', not 'Spectronaut'",
            id="first line Spectronaut alone",
        ),
        pytest.param(b"\x1f\x8b\x08\x00\xff\xfe", "must be UTF-8 text", id="binary bytes"),
    ],
)
def test_a_missing_or_malformed_field_is_a_params_error(source: bytes, message: str) -> None:
    """An input error, not a KeyError, ValueError or IndexError escaping the parser."""
    with pytest.raises(ParamsError, match=message):
        extract_params(BytesIO(source))


@pytest.mark.parametrize(
    ("fixture", "unit", "stated", "value"),
    [
        ("Spectronaut_static.txt", "Th", "0.5", 0.5),
        ("Spectronaut_static.txt", "Th", "7,5", 7.5),
        ("Spectronaut_relative.txt", "ppm", "7.5", 7.5),
        ("Spectronaut_relative.txt", "ppm", "7,5", 7.5),
    ],
)
def test_a_decimal_tolerance_keeps_its_fraction(
    fixture: str, unit: str, stated: str, value: float
) -> None:
    """``0.5`` Th is half a Thomson, not zero; some exports write a decimal comma."""
    source = _settings_with(
        f"MS1 Tolerance ({unit}):\t5", f"MS1 Tolerance ({unit}):\t{stated}", fixture
    )
    params = extract_params(BytesIO(source))
    assert params.precursor_mass_tolerance is not None
    assert params.precursor_mass_tolerance.value == value
    assert params.fragment_mass_tolerance is not None
    assert params.fragment_mass_tolerance.value == 5


def test_an_empty_tolerance_is_a_params_error() -> None:
    source = _settings_with(
        "MS1 Tolerance (Th):\t5", "MS1 Tolerance (Th):", "Spectronaut_static.txt"
    )
    with pytest.raises(ParamsError, match=r"MS1 Tolerance \(Th\) must be a number, not ''"):
        extract_params(BytesIO(source))


def _orbitrap_main_search(fixture: str) -> tuple[str, str, str]:
    """Split the fixture around Orbitrap's Main Search, leaving calibration and TOF intact."""
    source = (PROTEOBENCH_PARAMS / fixture).read_text(encoding="utf-8")
    lines = source.replace("Vendor: Bruker", "Vendor: Thermo").splitlines(keepends=True)
    orbitrap = next(i for i, line in enumerate(lines) if "Thermo Orbitrap:" in line)
    main = next(i for i, line in enumerate(lines) if i > orbitrap and "Main Search:" in line)
    tof = next(i for i, line in enumerate(lines) if "TOF:" in line)
    return "".join(lines[:main]), "".join(lines[main:tof]), "".join(lines[tof:])


def test_orbitrap_uses_its_own_main_search_tolerances() -> None:
    before, main, tof = _orbitrap_main_search("Spectronaut_static.txt")
    tof = tof.replace("MS1 Tolerance (Th):\t5", "MS1 Tolerance (Th):\t37")
    params = extract_params(StringIO(before + main + tof))
    assert params.precursor_mass_tolerance is not None
    assert params.precursor_mass_tolerance.value == 10
    assert params.fragment_mass_tolerance is not None
    assert params.fragment_mass_tolerance.value == 5


@pytest.mark.parametrize("fixture", ["Spectronaut_static.txt", "Spectronaut_relative.txt"])
@pytest.mark.parametrize("field", ["MS1 Tolerance", "MS2 Tolerance"])
def test_missing_orbitrap_tolerance_cannot_come_from_calibration_or_tof(
    fixture: str, field: str
) -> None:
    before, main, tof = _orbitrap_main_search(fixture)
    assert field in main
    incomplete = "".join(line for line in main.splitlines(keepends=True) if field not in line)

    with pytest.raises(ParamsError, match=rf"Thermo Orbitrap.*{field}"):
        extract_params(StringIO(before + incomplete + tof))


def test_main_search_ends_before_a_later_calibration_search() -> None:
    before, main, tof = _orbitrap_main_search("Spectronaut_static.txt")
    heading = main.splitlines(keepends=True)[0]
    calibration = main.replace("Main Search:", "Calibration Search:")
    with pytest.raises(ParamsError, match=r"Thermo Orbitrap.*MS1 Tolerance"):
        extract_params(StringIO(before + heading + calibration + tof))


def test_missing_orbitrap_main_search_cannot_select_tof() -> None:
    before, _, tof = _orbitrap_main_search("Spectronaut_static.txt")
    params = extract_params(StringIO(before + tof))
    assert params.precursor_mass_tolerance is None
    assert params.fragment_mass_tolerance is None


def test_instrument_outside_pulsar_tolerances_is_ignored() -> None:
    before, main, tof = _orbitrap_main_search("Spectronaut_static.txt")
    before = before.replace("Thermo Orbitrap:", "Other instrument:")
    later = "   ├─ Other settings\n   │  └─ Thermo Orbitrap:\n"
    params = extract_params(StringIO(before + later + main + tof))
    assert params.precursor_mass_tolerance is None
    assert params.fragment_mass_tolerance is None


def test_spectronaut_21_without_pulsar_tolerances() -> None:
    paths = committed_params("spectronaut/v21")
    assert paths is not None
    params = extract_params(paths[0])
    assert params.precursor_mass_tolerance is None
    assert params.fragment_mass_tolerance is None


def test_spectronaut_reports_disabled_cross_run_normalization() -> None:
    """A run without cross-run normalization says so, rather than naming the unused strategy."""
    text = (PROTEOBENCH_PARAMS / "Spectronaut_static.txt").read_text(encoding="utf-8")
    disabled = text.replace("Cross-Run Normalization:\tTrue", "Cross-Run Normalization:\tFalse")
    assert disabled != text

    assert extract_params(StringIO(disabled)).abundance_normalization_ions == "No normalization"
