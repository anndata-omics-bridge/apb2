"""Physical inputs join once, then ordinary rules decompose the shared result."""

from __future__ import annotations

import json
import re
from io import StringIO
from itertools import combinations
from pathlib import Path
from typing import TextIO

import mudata
import polars as pl
import pytest
from loguru import logger
from polars.testing import assert_frame_equal

from apb2.api import ParseRuleCompiler
from apb2.cli.app import app
from apb2.cli.conversion import (
    ConversionError,
    convert_all_from_rule_config,
    convert_from_rule_config,
)
from apb2.parserV2 import prepare_source as preparation_module
from apb2.parserV2.detect_document import (
    UNKNOWN_SEARCH_PARAMETERS,
    KnownParameters,
    RuleUnavailableError,
    detect_rule_documents,
    select_document_levels,
)
from apb2.parserV2.joins import alphadia, maxquant, metamorpheus, msangel, wombat
from apb2.parserV2.parse_quant.io.formats import read_parsed_levels
from apb2.parserV2.parse_quant.parameters.source import Folder, SingleFile
from apb2.parserV2.parse_quant.parameters.vendor_file import PlainFile
from apb2.parserV2.parse_quant.parser import ParserCollection
from apb2.parserV2.parse_rule_facade import ParseRuleFacade
from apb2.parserV2.prepare_source import InputPreparationError, PreparationInputs, PreparedTable
from apb2.parserV2.search_parameters.model import Parameters
from apb2.parserV2.vendor_parse_rules.document import make_rule_document
from apb2.parserV2.vendor_parse_rules.loader import load_rule_document
from apb2.parserV2.vendor_parse_rules.schema.base import QuantificationLevel
from parserV2.fixtures import committed_dir, committed_sample, input_files, parse_section
from parserV2.join_fixtures import (
    maxquant_tables,
    msangel_sheets,
    proline_workbook,
    prolinestudio_ions,
)

RULES = Path("src/apb2/parserV2/vendor_parse_rules/documents")
MAXQUANT_FILES = {
    "evidence": "evidence.txt",
    "peptidoform": "modificationSpecificPeptides.txt",
    "peptide": "peptides.txt",
    "protein": "proteinGroups.txt",
}
MAXQUANT_LEVELS: dict[str, QuantificationLevel] = {
    "evidence": "peptidoform_ion",
    "peptidoform": "peptidoform",
    "peptide": "peptide",
    "protein": "protein",
}
MAXQUANT_SUBSETS = [subset for size in range(1, 5) for subset in combinations(MAXQUANT_FILES, size)]


def _alphadia() -> dict[str, pl.DataFrame]:
    metadata = pl.DataFrame(
        {
            "mod_seq_charge_hash": ["18446744073709551615", "18446744073709551615", "2"],
            "sequence": ["PEPTIDE", "PEPTIDE", "OTHER"],
            "charge": ["2", "2", "3"],
            "mods": ["", "", ""],
            "mod_sites": ["", "", ""],
            "genes": ["G", "G", "H"],
            "proteins": ["P", "P", "Q"],
            "pg": ["P", "P", "Q"],
            "pg_master": ["P", "P", "Q"],
            "decoy": ["0", "0", "0"],
            "pg_qval": ["0.01", "0.01", "0.02"],
            "intensity": ["999", "888", "777"],
            "qval": ["0.001", "0.002", "0.003"],
            "proba": ["0.1", "0.2", "0.3"],
            "run": ["A", "B", "A"],
        }
    )
    matrix = pl.DataFrame(
        {"mod_seq_charge_hash": ["18446744073709551615"], "A": ["12"], "B": [None]}
    )
    return {"matrix": matrix, "precursors": metadata}


def test_alphadia_uses_matrix_not_secondary_measurements() -> None:
    result = alphadia.join(_alphadia())
    assert result["intensity"].to_list() == ["12", None]
    assert result["mod_seq_charge_hash"].to_list() == ["18446744073709551615"] * 2
    assert result["sequence"].to_list() == ["PEPTIDE"] * 2


def test_alphadia_join_keeps_precursor_values_by_hash_and_run() -> None:
    tables = _alphadia()
    tables["matrix"] = tables["matrix"].with_columns(pl.lit("5").alias("C"))
    result = alphadia.join(tables)
    assert result["run"].to_list() == ["A", "B", "C"]
    assert result["intensity"].to_list() == ["12", None, "5"]
    assert result["qval"].to_list() == ["0.001", "0.002", None]
    assert result["proba"].to_list() == ["0.1", "0.2", None]
    assert result["pg_qval"].to_list() == ["0.01"] * 3
    tables["precursors"] = pl.concat([tables["precursors"], tables["precursors"].head(1)])
    with pytest.raises(ValueError, match="duplicate hash and run"):
        alphadia.join(tables)


def test_alphadia_rejects_conflicting_or_missing_metadata() -> None:
    tables = _alphadia()
    tables["precursors"] = tables["precursors"].with_columns(
        pl.Series("sequence", ["PEPTIDE", "CONFLICT", "OTHER"])
    )
    with pytest.raises(ValueError, match="conflicting"):
        alphadia.join(tables)
    tables = _alphadia()
    tables["matrix"] = tables["matrix"].with_columns(pl.lit("absent").alias("mod_seq_charge_hash"))
    with pytest.raises(ValueError, match="without precursor metadata"):
        alphadia.join(tables)
    with pytest.raises(ValueError, match="companion"):
        alphadia.join({"matrix": tables["matrix"]})
    with pytest.raises(ValueError, match=r"precursor\.matrix\.tsv"):
        alphadia.join({"precursors": tables["precursors"]})


def test_alphadia_precursors_without_matrix_are_rejected(tmp_path: Path) -> None:
    """precursors.tsv repeats protein-group intensities on precursor rows; alone it fails."""
    folder = committed_dir("alphadia/v1_12")
    sample = committed_sample("alphadia/v1_12")
    assert folder is not None and sample is not None
    with pytest.raises(ConversionError, match=r"precursor\.matrix\.tsv"):
        convert_all_from_rule_config(
            data=sample / "sample.tsv",
            output=tmp_path / "converted.h5mu",
            rule_config=RULES / "alphadia/v1_12/rules.json",
            parameters_path=folder / "param_0..txt",
            software=None,
            checks="standard",
        )
    assert not (tmp_path / "converted.h5mu").exists()


def test_metamorpheus_drops_ambiguous_and_random_rt_peaks() -> None:
    columns = ("Full Sequence", "Full Sequences Mapped", "Peak intensity")
    assert metamorpheus.identify({"renamed.tsv": columns, "other.tsv": ("x",)}) == {
        "peaks": "renamed.tsv"
    }
    assert metamorpheus.identify({"other.tsv": ("x",)}) == {}
    peaks = pl.DataFrame(
        {
            "Full Sequence": ["PEPTIDEK", "SEQA|SEQB", "KEDITPEP", "PEPTIDER"],
            "Full Sequences Mapped": ["1", "2", "1", "1"],
            "Decoy Peptide": ["False", "False", "True", "False"],
            "Random RT": ["False", "False", "False", "True"],
            "Peak intensity": ["10.5", "7", "3", "4"],
        }
    )
    result = metamorpheus.join({"peaks": peaks})
    assert result["Full Sequence"].to_list() == ["PEPTIDEK", "KEDITPEP"]
    assert result["Decoy Peptide"].to_list() == ["False", "True"]
    assert result["Peak intensity"].to_list() == ["10.5", "3"]


def test_a_wombat_csv_in_a_folder_is_a_preparation_input(tmp_path: Path) -> None:
    (tmp_path / "peptides.csv").write_text(
        "modified_peptide,protein_group\nPEPTIDEK,P1\n", encoding="utf-8"
    )
    (tmp_path / "notes.txt").write_text("unrelated\n", encoding="utf-8")

    inputs = PreparationInputs.identify(Folder(tmp_path), "wombat")

    assert list(inputs.tables) == ["peptides"]
    assert inputs.prepare(tmp_path).frame.columns == ["modified_peptide", "protein_group"]


def test_wombat_drops_rows_naming_several_peptides_and_logs_them() -> None:
    columns = ("modified_peptide", "protein_group", "charge")
    assert wombat.identify({"peptides.csv": columns, "other.csv": ("x",)}) == {
        "peptides": "peptides.csv"
    }
    assert wombat.identify({"other.csv": ("x",)}) == {}
    table = pl.DataFrame(
        {
            "modified_peptide": ["PEPTIDEK", "[Acetyl]-SEQA|SEQB", None],
            "protein_group": ["P1", "P1;P2", "P3"],
        }
    )
    captured = StringIO()
    sink = logger.add(captured, format="{message}")
    try:
        result = wombat.join({"peptides": table})
    finally:
        logger.remove(sink)
    assert result["modified_peptide"].to_list() == ["PEPTIDEK", None]
    assert "wombat dropped 1 of 3 rows naming several peptides" in captured.getvalue()


_ION_SHEET = "Quantified peptide ions"
_PROTEIN_SHEET = "Protein sets"


def test_msangel_binds_its_ion_sheet_and_the_protein_sets_it_can_join() -> None:
    """Raw abundances mark MSAngel; both sheets need ``protein_set_id`` to join."""
    ions = ("sequence", "protein_set_id", "raw_abundance_A")
    sets = ("protein_set_id", "abundance_A")

    assert msangel.identify({_ION_SHEET: ions, _PROTEIN_SHEET: sets}) == {
        "peptidoform_ion": _ION_SHEET,
        "protein": _PROTEIN_SHEET,
    }
    assert msangel.identify({_ION_SHEET: ions}) == {"peptidoform_ion": _ION_SHEET}
    assert msangel.identify(
        {_ION_SHEET: ("sequence", "raw_abundance_A"), _PROTEIN_SHEET: sets}
    ) == {"peptidoform_ion": _ION_SHEET}
    assert msangel.identify({_ION_SHEET: ("sequence", "quant_is_valid_for_protein_set")}) == {}


def test_msangel_gives_each_ion_row_its_protein_sets_columns() -> None:
    """A shared peptide keeps one row per protein set, each with that set's values."""
    ions = pl.DataFrame(
        {
            "sequence": ["PEPTIDE", "PEPTIDE", "ACDMK"],
            "protein_set_id": ["4", "2", "1"],
            "raw_abundance_A": ["1", "1", "2"],
        }
    )
    sets = pl.DataFrame({"protein_set_id": ["1", "2", "4"], "abundance_A": ["10", "20", "40"]})

    joined = msangel.join({"peptidoform_ion": ions, "protein": sets})

    assert joined.columns == [
        "peptidoform_ion.sequence",
        "peptidoform_ion.protein_set_id",
        "peptidoform_ion.raw_abundance_A",
        "protein.protein_set_id",
        "protein.abundance_A",
    ]
    assert joined.get_column("protein.abundance_A").to_list() == ["40", "20", "10"]
    assert msangel.join({"peptidoform_ion": ions}).columns == joined.columns[:3]


@pytest.mark.parametrize(
    ("sets", "match"),
    [
        (["1", "1", "2"], "missing or duplicate"),
        (["1", None, "2"], "missing or duplicate"),
        (["1", "3", "4"], "1 ion rows name a protein set"),
    ],
)
def test_msangel_refuses_protein_sets_it_cannot_join(sets: list[str | None], match: str) -> None:
    ions = pl.DataFrame({"protein_set_id": ["1", "2"]})

    with pytest.raises(ValueError, match=match):
        msangel.join({"peptidoform_ion": ions, "protein": pl.DataFrame({"protein_set_id": sets})})


def test_a_workbook_offers_a_preparation_only_the_sheets_it_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MSAngel reads its two sheets and nothing else; a text preparation opens no workbook."""
    path = proline_workbook(tmp_path / "input_file.txt", *msangel_sheets())
    read: list[str] = []
    original_read = preparation_module.read_sheet

    def counted_read(workbook: Path, sheet: str, columns: list[str] | None) -> pl.DataFrame:
        read.append(sheet)
        return original_read(workbook, sheet, columns)

    monkeypatch.setattr(preparation_module, "read_sheet", counted_read)

    inputs = PreparationInputs.identify(SingleFile(path), "msangel")
    prepared = inputs.prepare(path)

    assert {role: table.name for role, (table, _header) in inputs.tables.items()} == {
        "peptidoform_ion": _ION_SHEET,
        "protein": _PROTEIN_SHEET,
    }
    assert read == [_ION_SHEET, _PROTEIN_SHEET]
    assert prepared.frame.height == 3, "one row per ion and protein set"
    assert [(table.file.role, table.file.format) for table in prepared.input_tables] == [
        ("peptidoform_ion", "xlsx"),
        ("protein", "xlsx"),
    ]
    assert PreparationInputs.identify(SingleFile(path), "wombat").tables == {}
    proline = proline_workbook(tmp_path / "proline.txt", prolinestudio_ions())
    assert PreparationInputs.identify(SingleFile(proline), "msangel").tables == {}


@pytest.mark.parametrize(
    ("protein_sets", "levels"),
    [(True, ["peptidoform_ion", "protein"]), (False, ["peptidoform_ion"])],
)
def test_an_msangel_workbook_converts_the_levels_its_sheets_carry(
    tmp_path: Path, protein_sets: bool, levels: list[str]
) -> None:
    """One prepared table serves both levels; without protein sets only the ions convert."""
    ions, sets = msangel_sheets()
    path = proline_workbook(tmp_path / "input_file.txt", ions, sets if protein_sets else None)
    folder = committed_dir("msangel")
    assert folder is not None

    detection = ParseRuleCompiler.detect(path, folder / "param_0..json").detection

    assert detection.software == "msangel"
    assert [selection.level for selection in detection.levels] == levels


@pytest.mark.parametrize("software", ["msangel", "prolinestudio"])
def test_a_shared_ion_lists_every_protein_set_and_keeps_the_best_as_its_group(
    tmp_path: Path, software: str
) -> None:
    """PEPTIDE/3 is listed under set FOUR (score 30) and set TWO (80.25, subset THREE).

    Its group, ``protein_assignment``, is the best-ranked set; its proteins,
    ``fasta_accessions``, are every set's.
    """
    cells = msangel_sheets()[0] if software == "msangel" else prolinestudio_ions()
    path = proline_workbook(tmp_path / "input_file.txt", cells)
    document = load_rule_document(RULES / f"{software}/rules.json")
    (selected,) = select_document_levels(
        document,
        SingleFile(path),
        ("peptidoform_ion",),
        KnownParameters(UNKNOWN_SEARCH_PARAMETERS),
    )
    facade = ParseRuleFacade(document, "peptidoform_ion", UNKNOWN_SEARCH_PARAMETERS)

    ion = (
        ParserCollection((selected.source.parser(facade, "standard"),), {})
        .parse()
        .levels["peptidoform_ion"]
    )

    var = ion.var.frame.select("sequence", "samesets_accessions", "Proteins")
    assert var.rows() == [
        ("ACDMK", "sp|P1|ONE", "sp|P1|ONE"),
        ("PEPTIDE", "sp|P2|TWO", "sp|P4|FOUR;sp|P2|TWO;sp|P3|THREE"),
    ]
    assert facade.working_parameters.column_roles["protein_assignment"] == "samesets_accessions"


def test_maxquant_higher_join_fanout_preserves_original_cells(tmp_path: Path) -> None:
    tables = maxquant_tables()
    del tables["evidence"]
    original = {name: frame.clone() for name, frame in tables.items()}
    joined = maxquant.join_wide(tables)
    for name in tables:
        assert_frame_equal(tables[name], original[name])
    assert not any(column.startswith("evidence.") for column in joined.columns)
    source = PreparedTable(tmp_path, joined, "maxquant_wide", (), 0.0)
    document = load_rule_document(RULES / "maxquant_wide/rules.json")
    parsers = tuple(
        source.parser(ParseRuleFacade(document, level, UNKNOWN_SEARCH_PARAMETERS), "standard")
        for level in ("peptidoform", "peptide", "protein")
    )
    parsed = ParserCollection(parsers, {}).parse().levels
    assert set(parsed) == {"peptidoform", "peptide", "protein"}
    protein = parsed["protein"]
    assert protein.obs.frame["Experiment"].to_list() == ["A", "B"]
    assert protein.layers["Intensity"].wide().rows() == [
        (100.0, 101.0),
        (200.0, None),
        (300.0, 301.0),
    ]
    assert parsed["peptide"].layers["Intensity"].wide().row(0) == (25.0,)


def test_maxquant_join_does_not_accept_evidence() -> None:
    tables = maxquant_tables()
    with pytest.raises(ValueError, match="evidence has its own preparation"):
        maxquant.join_wide(tables)


@pytest.mark.parametrize("suffix", [".parquet", ".h5mu", ".duckdb"])
def test_folder_conversion_joins_all_levels_and_round_trips(tmp_path: Path, suffix: str) -> None:
    names = {
        "evidence": "evidence.txt",
        "peptide": "peptides.txt",
        "peptidoform": "modificationSpecificPeptides.txt",
        "protein": "proteinGroups.txt",
    }
    for role, frame in maxquant_tables().items():
        frame.write_csv(tmp_path / names[role], separator="\t")
    result = convert_all_from_rule_config(
        data=tmp_path,
        output=tmp_path / f"output{suffix}",
        rule_config=RULES / "maxquant_wide/rules.json",
        parameters_path=None,
        software=None,
        checks="standard",
    )
    assert len(result.levels) == 4
    assert result.outputs == (
        tmp_path / f"output.raw_file{suffix}",
        tmp_path / f"output.experiment{suffix}",
    )
    assert not (tmp_path / f"output{suffix}").exists()
    ion = read_parsed_levels(result.outputs[0]).levels["peptidoform_ion"]
    ion_preparation = parse_section(ion.uns, "provenance")["input_preparation"]
    assert isinstance(ion_preparation, dict)
    assert ion_preparation["how"] == "maxquant_evidence"
    loaded = read_parsed_levels(result.outputs[1])
    sources = [
        parse_section(level.uns, "provenance")["input_preparation"]
        for level in loaded.levels.values()
    ]
    assert all(item == sources[0] for item in sources)
    assert {str(record["file_name"]) for record in input_files(loaded.uns)} == set(names.values())


def test_renamed_alphadia_companions_and_shared_preparation(tmp_path: Path) -> None:
    for index, frame in enumerate(_alphadia().values()):
        frame.write_csv(tmp_path / f"renamed_{index}.tsv", separator="\t")
    document = load_rule_document(RULES / "alphadia/v1_12/rules.json")
    selected = select_document_levels(
        document, Folder(tmp_path), document.levels, KnownParameters(UNKNOWN_SEARCH_PARAMETERS)
    )
    assert len(selected) == 1
    prepared = selected[0].source
    assert isinstance(prepared, PreparedTable)
    assert prepared.frame["intensity"].to_list() == ["12", None]


def test_conflicting_renamed_inputs_are_rejected(tmp_path: Path) -> None:
    for index in range(2):
        maxquant_tables()["evidence"].write_csv(tmp_path / f"renamed_{index}.txt", separator="\t")
    document = load_rule_document(RULES / "maxquant_wide/rules.json")
    with pytest.raises(InputPreparationError, match="multiple evidence inputs"):
        select_document_levels(
            document, Folder(tmp_path), document.levels, KnownParameters(UNKNOWN_SEARCH_PARAMETERS)
        )


@pytest.mark.parametrize("roles", MAXQUANT_SUBSETS, ids="+".join)
@pytest.mark.parametrize("suffix", [".parquet", ".h5mu", ".duckdb"])
def test_maxquant_every_nonempty_subset_round_trips_available_levels(
    tmp_path: Path, roles: tuple[str, ...], suffix: str
) -> None:
    tables = maxquant_tables()
    for role in roles:
        tables[role].write_csv(tmp_path / MAXQUANT_FILES[role], separator="\t")
    target = tmp_path / f"subset{suffix}"
    expected_levels = [MAXQUANT_LEVELS[role] for role in roles]
    detected = detect_rule_documents(
        Parameters(software_name="MaxQuant", software_version="2.6"),
        Folder(tmp_path),
        tuple(MAXQUANT_LEVELS.values()),
    )
    assert [item.level for item in detected.levels] == expected_levels
    prepared = [item.source for item in detected.levels if item.level != "peptidoform_ion"]
    assert all(source is prepared[0] for source in prepared)
    if "evidence" in roles:
        evidence = detected.levels[0].source
        assert isinstance(evidence, PreparedTable) and evidence.how == "maxquant_evidence"

    summary = convert_all_from_rule_config(
        data=tmp_path,
        output=target,
        rule_config=RULES / "maxquant_wide/rules.json",
        parameters_path=None,
        software=None,
        checks="standard",
    )
    assert [item.level for item in summary.levels] == expected_levels
    parsed = {
        name: level
        for path in summary.outputs
        for name, level in read_parsed_levels(path).levels.items()
    }
    assert list(parsed) == expected_levels
    assert len(summary.outputs) == (2 if "evidence" in roles and len(roles) > 1 else 1)
    expected_values = {
        "peptidoform_ion": [[20.0, 5.0]],
        "peptidoform": [[25.0]],
        "peptide": [[25.0]],
        "protein": [[100.0, 101.0], [200.0, None], [300.0, 301.0]],
    }
    if "protein" in parsed:
        expected_values["peptidoform"] = [[25.0, None]]
        expected_values["peptide"] = [[25.0, None]]
    for name, level in parsed.items():
        # HDF5 represents missing numeric cells as NaN; table backends retain nulls.
        values = level.layers["Intensity"].wide().cast(pl.Float64).fill_nan(None)
        assert values.rows() == [tuple(row) for row in expected_values[name]]
        obs_key = "Raw_file" if name == "peptidoform_ion" else "Experiment"
        expected_samples = {"peptidoform_ion": ["raw1", "raw2"], "protein": ["A", "B"]}.get(
            name, ["A", "B"] if "protein" in parsed else ["A"]
        )
        assert level.obs.frame[obs_key].to_list() == expected_samples
        preparation = parse_section(level.uns, "provenance")["input_preparation"]
        assert isinstance(preparation, dict)
        if name == "peptidoform_ion":
            assert preparation["how"] == "maxquant_evidence"
    for path in summary.outputs:
        names = {str(record["file_name"]) for record in input_files(read_parsed_levels(path).uns)}
        assert names == {MAXQUANT_FILES[role] for role in roles}
    if "protein" in parsed:
        protein = parsed["protein"]
        lfq = protein.layers["LFQ_intensity"].wide().cast(pl.Float64).fill_nan(None)
        assert lfq.rows() == [(110.0, 111.0), (210.0, None), (310.0, 311.0)]


@pytest.mark.parametrize("roles", MAXQUANT_SUBSETS, ids="+".join)
def test_maxquant_renamed_subsets_select_only_present_levels(
    tmp_path: Path, roles: tuple[str, ...]
) -> None:
    tables = maxquant_tables()
    for index, role in enumerate(roles):
        tables[role].write_csv(tmp_path / f"input_{index}.txt", separator="\t")
    document = load_rule_document(RULES / "maxquant_wide/rules.json")
    selected = select_document_levels(
        document, Folder(tmp_path), document.levels, KnownParameters(UNKNOWN_SEARCH_PARAMETERS)
    )
    assert [item.level for item in selected] == [MAXQUANT_LEVELS[role] for role in roles]
    prepared = [item.source for item in selected if item.level != "peptidoform_ion"]
    assert all(source is prepared[0] for source in prepared)
    if "evidence" in roles:
        evidence = selected[0].source
        assert isinstance(evidence, PreparedTable) and evidence.how == "maxquant_evidence"


def test_maxquant_repeated_evidence_references_do_not_expand_measurement_rows() -> None:
    tables = maxquant_tables()
    del tables["evidence"]
    for role, frame in tables.items():
        tables[role] = frame.with_columns(
            pl.lit(";".join(map(str, range(1000)))).alias("Evidence IDs")
        )
    joined = maxquant.join_wide(tables)
    assert joined.height == 3  # Three protein links, not 3,000 rows.
    assert joined["protein.Intensity A"].to_list() == ["100", "200", "300"]


def test_maxquant_absent_requested_level_fails_without_writing(tmp_path: Path) -> None:
    for role, table in maxquant_tables().items():
        if role != "evidence":
            table.write_csv(tmp_path / MAXQUANT_FILES[role], separator="\t")
    target = tmp_path / "missing.parquet"
    with pytest.raises(ConversionError, match="peptidoform_ion"):
        convert_from_rule_config(
            data=tmp_path,
            level="peptidoform_ion",
            output=target,
            rule_config=RULES / "maxquant_wide/rules.json",
            parameters_path=None,
            software=None,
            checks="standard",
        )
    assert not target.exists()


def test_maxquant_empty_subset_is_rejected() -> None:
    with pytest.raises(ValueError, match="at least one"):
        maxquant.join_wide({})


@pytest.mark.parametrize("suffix", [".parquet", ".h5mu", ".duckdb"])
def test_maxquant_one_to_one_experiments_align_to_raw_files(tmp_path: Path, suffix: str) -> None:
    tables = maxquant_tables()
    tables["evidence"] = tables["evidence"].with_columns(pl.Series("Experiment", ["B", "B", "A"]))
    for role, frame in tables.items():
        frame.write_csv(tmp_path / MAXQUANT_FILES[role], separator="\t")
    target = tmp_path / f"aligned{suffix}"
    summary = convert_all_from_rule_config(
        data=tmp_path,
        output=target,
        rule_config=RULES / "maxquant_wide/rules.json",
        parameters_path=None,
        software=None,
        checks="standard",
    )
    assert summary.outputs == (target,)
    result = read_parsed_levels(target)
    assert all(level.obs.key_columns == ("Raw_file",) for level in result.levels.values())
    protein = result.levels["protein"]
    assert protein.obs.frame["Raw_file"].to_list() == ["raw1", "raw2"]
    assert protein.obs.frame["Experiment"].to_list() == ["B", "A"]
    values = protein.layers["Intensity"].wide().cast(pl.Float64).fill_nan(None)
    assert values.rows() == [(101.0, 100.0), (None, 200.0), (301.0, 300.0)]
    ion = result.levels["peptidoform_ion"]
    # raw1 holds two evidence rows of the ion: intensities add up, PEP is the better row's.
    assert ion.layers["Intensity"].wide().row(0) == (20.0, 5.0)
    assert ion.layers["PEP"].wide().cast(pl.Float64).row(0) == (0.002, 0.05)
    if suffix == ".h5mu":
        stored = mudata.read_h5mu(target)
        assert stored.n_obs == 2
        assert set(stored.obs_names) == {"raw1", "raw2"}


def test_ion_only_reads_evidence_and_protein_groups_but_no_peptide_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for role, frame in maxquant_tables().items():
        frame.write_csv(tmp_path / MAXQUANT_FILES[role], separator="\t")
    original_read = preparation_module.pl.read_csv
    calls: list[Path] = []

    def counted_read(path: Path, **kwargs: object) -> pl.DataFrame:
        calls.append(path)
        return original_read(path, separator="\t", infer_schema=False, null_values=[""])

    monkeypatch.setattr(preparation_module.pl, "read_csv", counted_read)
    document = load_rule_document(RULES / "maxquant_wide/rules.json")
    selected = select_document_levels(
        document, Folder(tmp_path), ("peptidoform_ion",), KnownParameters(UNKNOWN_SEARCH_PARAMETERS)
    )
    assert len(selected) == 1
    assert sorted(calls) == sorted(
        tmp_path / MAXQUANT_FILES[role] for role in ("evidence", "protein")
    )


def test_a_forbidden_column_survives_a_preparations_column_selection(tmp_path: Path) -> None:
    """The evidence join reads only the columns its rules can use, and a forbidden one counts.

    No rule reads ``Mod. peptide ID`` and the join needs no such key, so the preparation would
    drop it; the ion level could then never see it. The test above is the positive control.
    """
    inputs = tmp_path / "input"
    inputs.mkdir()
    for role, frame in maxquant_tables().items():
        frame.write_csv(inputs / MAXQUANT_FILES[role], separator="\t")
    payload = json.loads((RULES / "maxquant_wide/rules.json").read_text(encoding="utf-8"))
    ion = next(
        table["levels"]["peptidoform_ion"]
        for table in payload["tables"]
        if "peptidoform_ion" in table["levels"]
    )
    ion["forbidden_columns"] = ["evidence.Mod. peptide ID"]
    document = make_rule_document(tmp_path / "rules.json", payload)

    # The prepared evidence names the column, so the only requested level refuses it.
    with pytest.raises(RuleUnavailableError, match=re.escape("['evidence.Mod. peptide ID']")):
        select_document_levels(
            document,
            Folder(inputs),
            ("peptidoform_ion",),
            KnownParameters(UNKNOWN_SEARCH_PARAMETERS),
        )


def test_each_preparation_reads_each_of_its_inputs_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for role, frame in maxquant_tables().items():
        frame.write_csv(tmp_path / MAXQUANT_FILES[role], separator="\t")
    original_read = preparation_module.pl.read_csv
    calls: list[Path] = []

    def counted_read(path: Path, **kwargs: object) -> pl.DataFrame:
        calls.append(path)
        return original_read(path, separator="\t", infer_schema=False, null_values=[""])

    monkeypatch.setattr(preparation_module.pl, "read_csv", counted_read)
    document = load_rule_document(RULES / "maxquant_wide/rules.json")
    select_document_levels(
        document, Folder(tmp_path), document.levels, KnownParameters(UNKNOWN_SEARCH_PARAMETERS)
    )
    # The evidence preparation reads proteinGroups for the group lookup, the higher join again.
    assert sorted(calls) == sorted(
        [tmp_path / filename for filename in MAXQUANT_FILES.values()]
        + [tmp_path / MAXQUANT_FILES["protein"]]
    )


def test_each_preparation_reads_each_folder_header_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for role, frame in maxquant_tables().items():
        frame.write_csv(tmp_path / MAXQUANT_FILES[role], separator="\t")
    original_open_text = PlainFile.open_text
    calls: list[str] = []

    def counted_open_text(file: PlainFile, encoding: str) -> TextIO:
        calls.append(file.name)
        return original_open_text(file, encoding)

    monkeypatch.setattr(PlainFile, "open_text", counted_open_text)
    document = load_rule_document(RULES / "maxquant_wide/rules.json")
    select_document_levels(
        document, Folder(tmp_path), document.levels, KnownParameters(UNKNOWN_SEARCH_PARAMETERS)
    )
    # Two preparations identify their inputs from the folder's headers; reading keeps them.
    assert sorted(calls) == sorted(2 * list(MAXQUANT_FILES.values()))


def test_cli_reports_both_resolution_outputs(tmp_path: Path) -> None:
    for role, frame in maxquant_tables().items():
        frame.write_csv(tmp_path / MAXQUANT_FILES[role], separator="\t")
    captured = StringIO()
    sink = logger.add(captured, format="{message}")
    with pytest.raises(SystemExit) as result:
        app(
            [
                "convert",
                str(tmp_path),
                "--rule-config",
                str(RULES / "maxquant_wide/rules.json"),
                "--format",
                "parquet",
                "--output",
                str(tmp_path / "output"),
            ]
        )
    assert result.value.code == 0
    logger.remove(sink)
    assert "output.raw_file.parquet" in captured.getvalue()
    assert "output.experiment.parquet" in captured.getvalue()
    assert not (tmp_path / "output.parquet").exists()


def test_maxquant_preparation_logs_each_table_and_the_join(tmp_path: Path) -> None:
    """A run killed while preparing still names the table or join it was in."""
    for role, frame in maxquant_tables().items():
        frame.write_csv(tmp_path / MAXQUANT_FILES[role], separator="\t")
    captured = StringIO()
    sink = logger.add(captured, format="{message}")
    try:
        with pytest.raises(SystemExit) as result:
            app(
                [
                    "convert",
                    str(tmp_path),
                    "--rule-config",
                    str(RULES / "maxquant_wide/rules.json"),
                    "--format",
                    "parquet",
                    "--output",
                    str(tmp_path / "output"),
                ]
            )
    finally:
        logger.remove(sink)
    assert result.value.code == 0
    messages = captured.getvalue()
    for table in ("modificationSpecificPeptides.txt", "peptides.txt", "proteinGroups.txt"):
        assert f"step=prepare.read start how=maxquant_wide table={table}" in messages
        assert f"step=prepare.read done how=maxquant_wide table={table} seconds=" in messages
    assert "step=prepare.join start how=maxquant_wide tables=" in messages
    assert "step=prepare.join done how=maxquant_wide tables=" in messages
    assert "prepare.join how=maxquant_wide rows=" in messages


def test_cli_directory_joins_before_ion_conversion(tmp_path: Path) -> None:
    for index, frame in enumerate(_alphadia().values()):
        frame.write_csv(tmp_path / f"input_{index}.tsv", separator="\t")
    with pytest.raises(SystemExit) as result:
        app(
            [
                "convert",
                str(tmp_path),
                "peptidoform_ion",
                "--rule-config",
                str(RULES / "alphadia/v1_12/rules.json"),
                "--format",
                "parquet",
                "--output",
                str(tmp_path / "output"),
            ]
        )
    assert result.value.code == 0
    parsed = read_parsed_levels(tmp_path / "output.parquet").levels["peptidoform_ion"]
    assert parsed.layers["intensity"].wide().row(0) == (12.0, None)
    assert parsed.layers["qval"].wide().row(0) == (0.001, 0.002)
    assert parsed.layers["proba"].wide().row(0) == (0.1, 0.2)
    assert "Protein_Group_QValue" not in parsed.var.frame.columns
