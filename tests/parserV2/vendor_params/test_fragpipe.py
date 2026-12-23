"""FragPipe workflow-file parser equivalence tests."""

from __future__ import annotations

from io import BytesIO, StringIO
from pathlib import Path

import pytest

from apb2.parserV2.search_parameters.model import MassTolerance, Parameters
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

# FragPipe 25 workflows and the values ProteoBench extracts from each, from ProteoBench's own
# test data: a DDA search, FragDIA on a predicted, a fine-tuned and an empirical library,
# FragDIA with entrapment, and DIA-NN on a predicted library.
V25_DDA = "fragpipe_v25_DDA_LFQ-MBR.workflow"
V25_FRAGDIA = "fragpipe_v25_DIA_PredLib.workflow"
V25_DIANN = "fragpipe_v25_DIA_PredLib_diann.workflow"
V25_EMPIRICAL = "fragpipe_v25_DIA_EmpLib_template.workflow"
V25_CASES = [
    V25_DDA,
    V25_FRAGDIA,
    V25_DIANN,
    V25_EMPIRICAL,
    "fragpipe_v25_DIA_TL-PredLib.workflow",
    "fragpipe_v25_DIA_entrapment_PredLib.workflow",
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


@pytest.mark.parametrize(
    ("diann_version", "strategy", "strategy_2", "method"),
    [
        ("1.8.2 beta 8", "0", "2", "Any LC (high accuracy)"),
        ("1.8.2 beta 8", "1", "2", "Any LC (high precision)"),
        ("1.8.2 beta 8", "2", "2", "Robust LC (high accuracy)"),
        ("1.8.2 beta 8", "3", "2", "Robust LC (high precision)"),
        ("1.8.2 beta 8", "7", "2", "7"),
        ("2.6.1", "3", "2", "QuantUMS (high precision)"),
        ("2.6.1", "3", "QuantUMS (high accuracy)", "QuantUMS (high accuracy)"),
    ],
)
def test_fragpipe_24_and_earlier_names_the_strategy_diann_ran_with(
    diann_version: str, strategy: str, strategy_2: str, method: str
) -> None:
    """FragPipe counts its drop-down entries from 0; DIA-NN 1.9 and later uses the second one."""
    folder = diann_version.replace(" ", "_")
    workflow = _workflow_with(
        {
            "fragpipe-config.bin-diann": f"C\\:\\tools\\diann\\{folder}\\win\\DiaNN.exe",
            "diann.quantification-strategy": strategy,
            "diann.quantification-strategy-2": strategy_2,
        }
    )

    assert extract_params(BytesIO(workflow)).quantification_method == method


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


@pytest.mark.parametrize("workflow_name", V25_CASES)
def test_fragpipe_25_matches_proteobench(workflow_name: str) -> None:
    """Every field ProteoBench records for a FragPipe 25 workflow, in its three run types."""
    params = extract_params(PROTEOBENCH_PARAMS / workflow_name)
    expected = proteobench_params.expected_csv(
        PROTEOBENCH_PARAMS / f"{Path(workflow_name).stem}_extracted_params.csv"
    )
    fields = [field for field in expected if field in Parameters.model_fields]

    assert len(fields) >= 27
    mismatches = proteobench_params.compare(params, expected, fields)
    assert not mismatches, f"{workflow_name}: " + "; ".join(mismatches)


@pytest.mark.parametrize(
    ("workflow_name", "acquisition_method", "search_engine", "quantification_software"),
    [
        pytest.param(V25_DDA, "unknown", "MSFragger", None, id="DDA"),
        pytest.param(V25_FRAGDIA, "DIA", "FragDIA", None, id="FragDIA"),
        pytest.param(V25_EMPIRICAL, "DIA", "MSFragger", None, id="FragDIA empirical library"),
        pytest.param(V25_DIANN, "DIA", "DIA-NN", "DIA-NN", id="DIA-NN"),
    ],
)
def test_fragpipe_25_run_type_names_the_engines(
    workflow_name: str,
    acquisition_method: str,
    search_engine: str,
    quantification_software: str | None,
) -> None:
    """Only DIA-NN's tables are read by another software's result rules."""
    params = extract_params(PROTEOBENCH_PARAMS / workflow_name)

    assert params.software_name == "FragPipe"
    assert params.software_version is not None
    assert params.software_version.startswith("25.0")
    assert params.acquisition_method == acquisition_method
    assert params.search_engine == search_engine
    assert params.quantification_software == quantification_software


def _v25_workflow_with(workflow_name: str, changes: dict[str, str | None]) -> bytes:
    """A FragPipe 25 workflow with lines replaced by key or by whole line; ``None`` drops one.

    A key is an entry's name, or a whole header line such as ``# DIA-NN version N/A``.
    """
    lines = (PROTEOBENCH_PARAMS / workflow_name).read_text(encoding="utf-8").splitlines()
    for key, value in changes.items():
        rows = [
            index for index, line in enumerate(lines) if line == key or line.split("=", 1)[0] == key
        ]
        assert len(rows) == 1, f"{workflow_name} does not hold one {key!r} line"
        if value is None:
            del lines[rows[0]]
        else:
            lines[rows[0]] = value if key.startswith("#") else f"{key}={value}"
    return "\n".join(lines).encode()


def _v25(workflow_name: str, changes: dict[str, str | None]) -> Parameters:
    return extract_params(BytesIO(_v25_workflow_with(workflow_name, changes)))


def _ppm(value: float) -> MassTolerance:
    return MassTolerance(mode="absolute", value=value, unit="ppm")


def test_fragpipe_25_reports_no_version_for_a_tool_that_is_not_installed() -> None:
    """FragPipe writes ``N/A`` as the version of a DIA-NN it was given no executable of."""
    params = extract_params(PROTEOBENCH_PARAMS / V25_DIANN)

    assert params.quantification_software == "DIA-NN"
    assert params.quantification_software_version is None
    assert params.search_engine_version is None


def test_fragpipe_25_reads_the_stated_diann_version() -> None:
    params = _v25(V25_DIANN, {"# DIA-NN version N/A": "# DIA-NN version 2.2.0"})

    assert params.quantification_software_version == "2.2.0"
    assert params.search_engine_version == "2.2.0"
    assert params.quantification_method == "QuantUMS (high precision)"
    assert params.protein_inference == "DIA-NN"


def test_fragpipe_25_reads_the_settings_an_older_diann_runs_with() -> None:
    """DIA-NN before 1.9 has no QuantUMS, and before 2.0 infers proteins with the relaxed mode."""
    params = _v25(V25_DIANN, {"# DIA-NN version N/A": "# DIA-NN version 1.8.2 beta 8"})

    assert params.quantification_software_version == "1.8.2 beta 8"
    assert params.quantification_method == "Robust LC (high precision)"
    assert params.protein_inference == "DIA-NN (relaxed)"


def test_fragpipe_25_reads_the_version_a_built_in_workflow_was_saved_with() -> None:
    """A built-in workflow has no version block, only ``workflow.saved-with-ver``."""
    params = extract_params(PROTEOBENCH_PARAMS / V25_EMPIRICAL)

    assert params.software_version == "25.0-build21"
    assert params.search_engine_version is None


@pytest.mark.parametrize(
    ("workflow_name", "changes", "expected"),
    [
        pytest.param(
            V25_FRAGDIA,
            {"fragdia.run-precursor-q": "1", "fragdia.global-protein-q": "1.0"},
            {"ident_fdr_psm": None, "ident_fdr_peptide": 0.01, "ident_fdr_protein": None},
            id="FragDIA threshold of 1 filters nothing",
        ),
        pytest.param(
            V25_DDA,
            {"phi-report.pep-fdr": "1", "phi-report.prot-fdr": "0.05"},
            {"ident_fdr_psm": 0.01, "ident_fdr_peptide": None, "ident_fdr_protein": 0.05},
            id="Philosopher thresholds",
        ),
        pytest.param(
            V25_DIANN,
            {"diann.cmd-opts": "--mass-acc 15 --mass-acc-ms1=10 --mass-acc-cal 30"},
            {"precursor_mass_tolerance": _ppm(10), "fragment_mass_tolerance": _ppm(15)},
            id="DIA-NN mass accuracy options",
        ),
        pytest.param(
            V25_DIANN,
            {"diann.redo-protein-inference": "false"},
            {"protein_inference": None},
            id="DIA-NN keeps a predicted library's proteins",
        ),
        pytest.param(
            V25_DIANN,
            {"diann.library": "C\\:\\libs\\human.parquet"},
            {
                "predictors_library": "User defined speclib",
                "min_precursor_charge": None,
                "max_precursor_charge": None,
                "min_precursor_mz": None,
                "max_precursor_mz": None,
            },
            id="DIA-NN user library",
        ),
        pytest.param(
            V25_FRAGDIA,
            {"fragdia.library": "library.parquet"},
            {"predictors_library": "User defined speclib", "max_precursor_charge": None},
            id="FragDIA user library",
        ),
        pytest.param(
            V25_FRAGDIA,
            {"fragdia.cmd-opts": "--threads 8 --protein-inference=0"},
            {"protein_inference": None},
            id="FragDIA inference off with a predicted library",
        ),
        pytest.param(
            V25_EMPIRICAL,
            {"fragdia.cmd-opts": "--protein-inference 0"},
            {"protein_inference": "ProteinProphet: --maxppmdiff 2000000 --minprob 0.5"},
            id="FragDIA inference off with an empirical library",
        ),
        pytest.param(
            V25_EMPIRICAL,
            {"fragdia.cmd-opts": "--protein-inference 0 --protein-inference 1"},
            {"protein_inference": "FragDIA"},
            id="the last FragDIA inference option counts",
        ),
        pytest.param(
            V25_FRAGDIA,
            {"fragdia.two-pass": "false", "fragdia.maxlfq": "false"},
            {"enable_match_between_runs": False, "quantification_method": "FragDIA (blend)"},
            id="FragDIA single pass without MaxLFQ",
        ),
        pytest.param(
            V25_FRAGDIA,
            {"pred-spec-lib.cmd-opts": '--model "C\\:\\my models\\m.bin" --min-frag-mz 150'},
            {"min_fragment_mz": 150.0},
            id="FragCast lowest fragment m/z",
        ),
        pytest.param(
            V25_FRAGDIA,
            {
                "pred-spec-lib.cmd-opts": "--min-frag-mz 150",
                "fragpipe-config.use-prediction-server": "true",
            },
            {"min_fragment_mz": None},
            id="a prediction server takes no FragCast option",
        ),
        pytest.param(
            V25_FRAGDIA,
            {"pred-spec-lib.cmd-opts": "--min-frag-mz low"},
            {"min_fragment_mz": None},
            id="unreadable FragCast lowest fragment m/z",
        ),
        pytest.param(
            V25_DDA,
            {
                "msfragger.override_charge": "true",
                "msfragger.misc.fragger.precursor-charge-lo": "2",
            },
            {"min_precursor_charge": 2, "max_precursor_charge": 4},
            id="overridden DDA charge range",
        ),
        pytest.param(
            V25_DDA,
            {"msfragger.search_enzyme_name_1": "nonspecific", "msfragger.search_enzyme_cut_1": "@"},
            {"allowed_miscleavages": None},
            id="nonspecific digestion counts no missed cleavage",
        ),
        pytest.param(
            V25_DDA,
            {"ionquant.normalization": "0", "quantitation.run-label-free-quant": "false"},
            {
                "abundance_normalization_ions": "No normalization",
                "enable_match_between_runs": None,
            },
            id="DDA without label-free quantification",
        ),
        pytest.param(
            V25_DDA,
            {"dia.run-dia-quant": "true", "fragdia.run-fragdia": "false"},
            {"acquisition_method": "unknown", "search_engine": "MSFragger"},
            id="DIA quantification on without an engine",
        ),
        pytest.param(
            V25_DIANN,
            {"diann.quantification-strategy-2": "QuantUMS"},
            {"quantification_method": "QuantUMS"},
            id="a DIA-NN strategy written as text is kept",
        ),
        pytest.param(
            V25_FRAGDIA,
            {"fragdia.cmd-opts": '--note "open --protein-inference 0'},
            {"protein_inference": None},
            id="an open quote splits FragDIA options at whitespace",
        ),
        pytest.param(
            V25_EMPIRICAL,
            {"speclibgen.run-speclibgen": "false"},
            {"predictors_library": None, "search_engine": "FragDIA", "max_precursor_charge": None},
            id="DIA quantification without a library",
        ),
        pytest.param(
            V25_DDA,
            {"# FragPipe version 25.0": "# FragPipePlus version 25.1"},
            {"software_version": "25.1"},
            id="FragPipePlus version line",
        ),
    ],
)
def test_fragpipe_25_setting_is_read(
    workflow_name: str, changes: dict[str, str | None], expected: dict[str, object]
) -> None:
    params = _v25(workflow_name, changes)

    assert {field: getattr(params, field) for field in expected} == expected


@pytest.mark.parametrize(
    ("workflow_name", "changes", "message"),
    [
        pytest.param(
            V25_FRAGDIA,
            {"fragdia.precursor-tol": "wide"},
            "fragdia.precursor-tol must be a number",
            id="text FragDIA tolerance",
        ),
        pytest.param(
            V25_FRAGDIA,
            {"pred-spec-lib.min-charge": "0"},
            "pred-spec-lib.min-charge must be at least 1",
            id="library charge zero",
        ),
        pytest.param(
            V25_EMPIRICAL,
            {"msfragger.misc.fragger.precursor-charge-hi": "four"},
            "precursor-charge-hi must be a whole number",
            id="text MSFragger-DIA charge",
        ),
        pytest.param(
            V25_DDA,
            {"phi-report.psm-fdr": "strict"},
            "phi-report.psm-fdr must be a number",
            id="text Philosopher FDR",
        ),
        pytest.param(
            V25_DIANN,
            {"diann.run-specific-precursor-qvalue": "strict"},
            "diann.run-specific-precursor-qvalue must be a number",
            id="text DIA-NN q-value",
        ),
        pytest.param(
            V25_DDA,
            {"msfragger.digest_min_length": None},
            "lacks 'msfragger.digest_min_length'",
            id="missing minimum length",
        ),
    ],
)
def test_a_malformed_fragpipe_25_field_is_a_params_error(
    workflow_name: str, changes: dict[str, str | None], message: str
) -> None:
    with pytest.raises(ParamsError, match=message):
        _v25(workflow_name, changes)
