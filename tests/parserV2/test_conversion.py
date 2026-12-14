"""The Parser V2 application boundary used by ``apb2 convert``."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from io import StringIO
from pathlib import Path
from typing import Literal, Never

import anndata
import mudata
import polars as pl
import pytest
from loguru import logger

import apb2.api as public_api
from apb2.api import ConversionError, ParseRuleCompiler
from apb2.cli import conversion as conversion_application
from apb2.cli.conversion import (
    convert_all_from_packaged_rules,
    convert_from_packaged_rules,
)
from apb2.parserV2 import compile as compilation_module
from apb2.parserV2 import detect_document as detection_module
from apb2.parserV2.detect_document import (
    AmbiguousRuleError,
    detect_rule_documents,
)
from apb2.parserV2.detect_document import guess_software as guess_packaged_software
from apb2.parserV2.parse_quant import delimited_input
from apb2.parserV2.parse_quant.io import formats
from apb2.parserV2.parse_quant.io.json_representation import sidecar_path
from apb2.parserV2.parse_quant.io.metadata import NAMESPACE, PARSE_NAMESPACE
from apb2.parserV2.parse_quant.parameters.source import Folder, SingleFile
from apb2.parserV2.search_parameters.model import Parameters
from apb2.parserV2.vendor_params.registry import parse_params
from apb2.parserV2.vendor_parse_rules.loader import load_rule_document
from apb2.parserV2.vendor_parse_rules.schema.base import LEVELS, QuantificationLevel
from parserV2.fixtures import (
    PackagedDocument,
    committed_dir,
    committed_sample,
    document_pairs,
    input_files,
    search_parameters_record,
)
from parserV2.join_fixtures import maxquant_tables


class _StopAfterParserSelection(Exception):
    """End a precedence test immediately after the parameter parser is selected."""


def test_public_api_exposes_result_io_without_storage_declarations() -> None:
    assert callable(public_api.read_parsed_levels)
    assert callable(public_api.write_parsed_levels)
    assert not hasattr(public_api, "AnnDataOutput")
    assert not hasattr(public_api, "ParquetOutput")
    assert not hasattr(public_api, "AnnDataChecks")


def _diann_v2() -> PackagedDocument:
    return next(pair for pair in document_pairs() if pair.key == "diann/v2")


def _parameter_file(pair: PackagedDocument) -> Path:
    data = pair.required_data_path()
    (parameters,) = sorted(data.parent.glob("param_0.*"))
    return parameters


_MAXQUANT_TABLES: tuple[tuple[QuantificationLevel, str, str], ...] = (
    ("peptidoform_ion", "maxquant", "evidence.txt"),
    (
        "peptidoform",
        "maxquant_modificationspecificpeptides",
        "modificationSpecificPeptides.txt",
    ),
    ("peptide", "maxquant_peptides", "peptides.txt"),
    ("protein", "maxquant_proteingroups", "proteinGroups.txt"),
)


def _maxquant_parameters() -> Path:
    folder = committed_dir("maxquant")
    assert folder is not None
    return folder / "param_0..xml"


def _maxquant_folder(
    destination: Path,
    levels: tuple[QuantificationLevel, ...],
) -> Path:
    destination.mkdir()
    tables = maxquant_tables()
    for level, _fixture, file_name in _MAXQUANT_TABLES:
        if level not in levels:
            continue
        role = "evidence" if level == "peptidoform_ion" else level
        tables[role].write_csv(destination / file_name, separator="\t")
    return destination


def test_packaged_conversion_records_the_parameter_file_once_at_the_root(tmp_path: Path) -> None:
    pair = _diann_v2()
    data = pair.required_data_path()
    parameters_path = _parameter_file(pair)
    target = tmp_path / "protein.h5ad"

    result = convert_from_packaged_rules(
        data=data,
        level="protein",
        output=target,
        parameters_path=parameters_path,
        software=None,
        checks="standard",
    )

    assert result.software == "diann"
    assert target.is_file()
    stored = anndata.read_h5ad(target)
    provenance = stored.uns["protein"][NAMESPACE][PARSE_NAMESPACE]["provenance"]
    assert "search_parameters" not in provenance
    assert "rule_selection_method" not in provenance
    uns = formats.read_parsed_levels(target).uns
    record = search_parameters_record(uns)
    assert list(record) == ["parameters"]
    parameter_file = input_files(uns)[0]
    assert parameter_file["role"] == "parameter_file"
    assert parameter_file["file_name"] == parameters_path.name
    assert parameter_file["sha256"] == hashlib.sha256(parameters_path.read_bytes()).hexdigest()
    assert Parameters.model_validate(record["parameters"]) == parse_params(
        parameters_path, software="diann"
    )
    representation = json.loads(sidecar_path(target).read_text(encoding="utf-8"))
    assert representation["levels"][0]["name"] == "protein"
    assert representation["root"]["apb"]["parse"]["provenance"]["search_parameters"] == record
    assert str(parameters_path.parent) not in json.dumps(representation["root"])
    assert "search_parameters" not in representation["levels"][0]["apb"]["parse"]["provenance"]


@pytest.mark.parametrize("suffix", (".h5ad", ".h5mu", ".parquet", ".duckdb"))
def test_the_search_parameter_record_survives_every_result_format(
    tmp_path: Path, suffix: str
) -> None:
    pair = _diann_v2()
    compiler = ParseRuleCompiler.detect(
        pair.required_data_path(), _parameter_file(pair), requested_levels=("protein",)
    )
    parsed = compiler.compile().parse()
    target = tmp_path / f"protein{suffix}"

    formats.write_parsed_levels(parsed, target)

    assert search_parameters_record(
        formats.read_parsed_levels(target).uns
    ) == search_parameters_record(parsed.uns)


def test_packaged_conversion_logs_separate_phase_timings(tmp_path: Path) -> None:
    pair = _diann_v2()
    captured = StringIO()
    sink = logger.add(captured, format="{message}")
    try:
        convert_from_packaged_rules(
            data=pair.required_data_path(),
            level="protein",
            output=tmp_path / "protein.h5ad",
            parameters_path=_parameter_file(pair),
            software=None,
            checks="standard",
        )
    finally:
        logger.remove(sink)

    messages = captured.getvalue()
    phases = re.findall(
        r"conversion phase=(compile|read|parse|write) seconds=(\d+\.\d{3})",
        messages,
    )
    assert [phase for phase, _seconds in phases] == ["compile", "read", "parse", "write"]
    assert all(float(seconds) >= 0 for _phase, seconds in phases)
    assert re.search(
        r"conversion level=protein read_seconds=\d+\.\d{3} "
        r"parse_seconds=\d+\.\d{3}",
        messages,
    )


def test_packaged_conversion_logs_each_step_start_and_end(tmp_path: Path) -> None:
    """Every step logs its start, so the last start line locates a killed conversion."""
    pair = _diann_v2()
    captured = StringIO()
    sink = logger.add(captured, format="{message}")
    try:
        convert_from_packaged_rules(
            data=pair.required_data_path(),
            level="protein",
            output=tmp_path / "protein.h5ad",
            parameters_path=_parameter_file(pair),
            software=None,
            checks="standard",
        )
    finally:
        logger.remove(sink)

    messages = captured.getvalue()
    steps = re.findall(r"step=(\S+) start", messages)
    assert steps == [
        "detect",
        "read",
        "parse.decompose",
        "parse.obs",
        "parse.var",
        "parse.layers",
        "parse.validate",
        "parse.park",
        "write",
    ]
    for step in steps:
        assert re.search(
            rf"step={re.escape(step)} done\b.* seconds=\d+\.\d{{3}} peak_rss_gb=(\d+\.\d|n/a)",
            messages,
        ), step
    assert re.search(r"detected level=protein rule=\S+/rules\.json", messages)


def test_in_memory_vendor_parse_returns_typed_inputs_without_writing(tmp_path: Path) -> None:
    pair = _diann_v2()
    parameters_path = _parameter_file(pair)

    compiler = ParseRuleCompiler.detect(
        pair.required_data_path(),
        parameters_path,
        requested_levels=("protein",),
    )
    parsed = compiler.compile().parse()

    assert compiler.parameters == parse_params(parameters_path, software="diann")
    assert compiler.detection.software == "diann"
    assert list(parsed.levels) == ["protein"]
    record = search_parameters_record(parsed.uns)
    assert Parameters.model_validate(record["parameters"]) == compiler.parameters
    assert list(parsed.uns) == ["provenance"]
    assert list(tmp_path.iterdir()) == []


def test_packaged_conversion_without_a_level_writes_every_compatible_modality(
    tmp_path: Path,
) -> None:
    pair = _diann_v2()
    data = pair.required_data_path()
    parameters_path = _parameter_file(pair)
    target = tmp_path / "all.h5mu"

    result = convert_all_from_packaged_rules(
        data=data,
        output=target,
        parameters_path=parameters_path,
        software=None,
        checks="standard",
    )

    stored = mudata.read_h5mu(target)
    assert list(stored.mod) == [summary.level for summary in result.levels]
    assert set(stored.mod) >= {"peptidoform_ion", "protein"}
    assert "search_parameters" in stored.uns[NAMESPACE][PARSE_NAMESPACE]["provenance"]
    assert all(
        "search_parameters" not in modality.uns[NAMESPACE][PARSE_NAMESPACE]
        and "search_parameters_path" not in modality.uns[NAMESPACE][PARSE_NAMESPACE]
        and "rule_selection_method" not in modality.uns[NAMESPACE][PARSE_NAMESPACE]
        for modality in stored.mod.values()
    )
    representation = json.loads(sidecar_path(target).read_text(encoding="utf-8"))
    assert [level["name"] for level in representation["levels"]] == list(stored.mod)


def _diann_v2_with_gene_names(target: Path) -> tuple[Path, list[str]]:
    """The committed DIA-NN 2 sample with synthetic gene names and per-gene values.

    The first two protein groups share ``GENEA``, the last five and the rows without a protein
    group carry no gene name, and every other group has a gene of its own; each run and gene
    gets one value, as DIA-NN writes.
    """
    sample = pl.read_parquet(_diann_v2().required_data_path())
    groups = sorted(group for group in sample.get_column("Protein.Group").unique() if group)
    genes = ["GENEA", "GENEA", *(f"GENE{index}" for index in range(len(groups) - 7)), *[""] * 5]
    named = pl.col("Genes") != ""
    value = (pl.col("Run").rank("dense") * 1000 + pl.col("Genes").rank("dense")).cast(pl.Float32)
    sample = (
        sample.drop("Genes")
        .join(
            pl.DataFrame({"Protein.Group": groups, "Genes": genes}),
            on="Protein.Group",
            how="left",
            maintain_order="left",
        )
        .with_columns(pl.col("Genes").fill_null(""))
        .with_columns(
            pl.when(named).then(value).otherwise(0.0).cast(pl.Float32).alias(column)
            for column in ("Genes.MaxLFQ", "Genes.TopN")
        )
        .with_columns(
            pl.when(named & (pl.col("Precursor.Charge") == 2))
            .then(pl.col("Genes.MaxLFQ"))
            .otherwise(0.0)
            .cast(pl.Float32)
            .alias("Genes.MaxLFQ.Unique"),
            pl.when(named).then(value / 1e6).otherwise(1.0).cast(pl.Float32).alias("GG.Q.Value"),
        )
    )
    data = target / "report.parquet"
    sample.write_parquet(data)
    return data, sorted({gene for gene in genes if gene})


def test_a_diann_report_with_gene_names_converts_a_gene_level(tmp_path: Path) -> None:
    data, genes = _diann_v2_with_gene_names(tmp_path)

    parsed = ParseRuleCompiler.detect(data, _parameter_file(_diann_v2())).compile().parse()

    assert list(parsed.levels) == ["peptidoform_ion", "protein", "gene"]
    assert parsed.hierarchy is not None
    assert parsed.hierarchy.level_names[-2:] == ("protein", "gene")
    gene, protein, ion = (parsed.levels[level] for level in ("gene", "protein", "peptidoform_ion"))
    assert gene.var.key_columns == ("Genes",)
    assert sorted(gene.var.frame.get_column("Genes").to_list()) == genes
    assert "Decoy" not in gene.var.frame.columns
    assert gene.primary_layer_name == "Genes_MaxLFQ"
    assert {"Genes_MaxLFQ", "Genes_MaxLFQ_Unique", "GG_Q_Value"} <= set(gene.layers)
    assert not any(name.startswith("Genes_") for name in protein.layers)
    assert "GG_Q_Value" not in ion.layers
    assert protein.var.roles["gene_assignment"] == "Genes"
    assert ion.var.roles["gene_assignment"] == "Genes"
    shared = protein.var.frame.filter(pl.col("Genes") == "GENEA")
    assert shared.height == 2
    assert "levels_without_features" not in parsed.uns


def test_a_diann_report_without_gene_names_has_no_gene_level(tmp_path: Path) -> None:
    pair = _diann_v2()
    target = tmp_path / "all.parquet"

    parsed = (
        ParseRuleCompiler.detect(pair.required_data_path(), _parameter_file(pair)).compile().parse()
    )
    formats.write_parsed_levels(parsed, target)

    assert list(parsed.levels) == ["peptidoform_ion", "protein"]
    assert formats.read_parsed_levels(target).uns["levels_without_features"] == ["gene"]


@pytest.mark.parametrize(
    "suffix",
    (".h5mu", ".parquet", ".duckdb"),
)
def test_maxquant_folder_converts_all_tables_in_canonical_order(
    tmp_path: Path,
    suffix: str,
) -> None:
    folder = _maxquant_folder(
        tmp_path / "maxquant",
        ("peptidoform_ion", "peptidoform", "peptide", "protein"),
    )
    target = tmp_path / f"all{suffix}"

    result = convert_all_from_packaged_rules(
        data=folder,
        output=target,
        parameters_path=_maxquant_parameters(),
        software=None,
        checks="standard",
    )

    expected = ["peptidoform_ion", "peptidoform", "peptide", "protein"]
    assert [summary.level for summary in result.levels] == expected
    assert result.outputs == (
        target.with_name(f"all.raw_file{suffix}"),
        target.with_name(f"all.experiment{suffix}"),
    )
    assert not target.exists()
    assert [
        name for path in result.outputs for name in formats.read_parsed_levels(path).levels
    ] == expected
    for path in result.outputs:
        assert path.is_dir() if suffix == ".parquet" else path.is_file()
        assert sidecar_path(path).is_file()


@pytest.mark.parametrize(
    ("available", "expected"),
    (
        (("peptidoform_ion", "peptide", "protein"), ("peptidoform_ion", "peptide", "protein")),
        (("peptidoform_ion", "peptide"), ("peptidoform_ion", "peptide")),
        (("peptidoform_ion", "protein"), ("peptidoform_ion", "protein")),
        (("peptidoform_ion",), ("peptidoform_ion",)),
    ),
)
def test_maxquant_folder_detection_skips_missing_tables(
    tmp_path: Path,
    available: tuple[QuantificationLevel, ...],
    expected: tuple[QuantificationLevel, ...],
) -> None:
    folder = _maxquant_folder(tmp_path / "maxquant", available)
    parameters = parse_params(_maxquant_parameters(), software="maxquant")

    detected = detect_rule_documents(parameters, Folder(path=folder), LEVELS)

    assert tuple(selection.level for selection in detected.levels) == expected


def test_maxquant_folder_explicit_level_decomposes_only_requested_level(tmp_path: Path) -> None:
    folder = _maxquant_folder(tmp_path / "maxquant", ("peptidoform_ion", "peptide", "protein"))
    target = tmp_path / "peptide.h5ad"

    result = convert_from_packaged_rules(
        data=folder,
        level="peptide",
        output=target,
        parameters_path=_maxquant_parameters(),
        software=None,
        checks="standard",
    )

    assert [summary.level for summary in result.levels] == ["peptide"]
    assert list(formats.read_parsed_levels(target).levels) == ["peptide"]


def test_maxquant_folder_missing_explicit_level_names_expected_table(tmp_path: Path) -> None:
    folder = _maxquant_folder(tmp_path / "maxquant", ("peptidoform_ion",))
    target = tmp_path / "peptide.h5ad"

    with pytest.raises(ConversionError, match="level 'peptide' is unavailable"):
        convert_from_packaged_rules(
            data=folder,
            level="peptide",
            output=target,
            parameters_path=_maxquant_parameters(),
            software=None,
            checks="standard",
        )

    assert not target.exists()
    assert not sidecar_path(target).exists()


def test_maxquant_folder_malformed_present_table_aborts_before_write(tmp_path: Path) -> None:
    folder = _maxquant_folder(tmp_path / "maxquant", ("peptidoform_ion",))
    (folder / "peptides.txt").write_text("not\ta\tMaxQuant\theader\n", encoding="utf-8")
    target = tmp_path / "all.h5mu"

    with pytest.raises(ConversionError, match=r"peptides\.txt lacks the columns"):
        convert_all_from_packaged_rules(
            data=folder,
            output=target,
            parameters_path=_maxquant_parameters(),
            software=None,
            checks="standard",
        )

    assert not target.exists()
    assert not sidecar_path(target).exists()


def test_maxquant_folder_per_level_parse_failure_aborts_before_write(tmp_path: Path) -> None:
    folder = _maxquant_folder(tmp_path / "maxquant", ("peptidoform_ion", "peptide"))
    peptide_table = folder / "peptides.txt"
    lines = peptide_table.read_text(encoding="utf-8").splitlines()
    peptide_table.write_text("\n".join((*lines, lines[1], "")), encoding="utf-8")
    target = tmp_path / "all.h5mu"

    with pytest.raises(ConversionError, match="duplicate row IDs"):
        convert_all_from_packaged_rules(
            data=folder,
            output=target,
            parameters_path=_maxquant_parameters(),
            software=None,
            checks="standard",
        )

    assert not target.exists()
    assert not sidecar_path(target).exists()


def test_explicit_rule_config_binds_its_one_document_from_a_folder(tmp_path: Path) -> None:
    folder = _maxquant_folder(tmp_path / "maxquant", ("peptidoform_ion", "peptide"))
    target = tmp_path / "peptidoform_ion.h5ad"
    document = next(pair for pair in document_pairs() if pair.key == "maxquant_wide")

    result = conversion_application.convert_from_rule_config(
        data=folder,
        level="peptidoform_ion",
        output=target,
        rule_config=document.parser_v2_path,
        parameters_path=None,
        software=None,
        checks="standard",
    )

    assert [summary.level for summary in result.levels] == ["peptidoform_ion"]
    assert list(formats.read_parsed_levels(target).levels) == ["peptidoform_ion"]


@pytest.mark.parametrize(
    ("software", "inferred", "expected"),
    (
        ("software-choice", "source-choice", "softwarechoice"),
        (None, "source-choice", "source-choice"),
    ),
)
def test_parameter_parser_selection_precedence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    software: str | None,
    inferred: str,
    expected: str,
) -> None:
    selected: list[str] = []

    def infer(_source: object) -> str:
        return inferred

    def stop_after_selection(_path: object, software: str) -> Parameters:
        selected.append(software)
        raise _StopAfterParserSelection

    monkeypatch.setattr(compilation_module, "guess_software", infer)
    monkeypatch.setattr(compilation_module, "parse_params", stop_after_selection)
    parameters = tmp_path / "parameters.txt"
    parameters.write_text("", encoding="utf-8")

    with pytest.raises(_StopAfterParserSelection):
        convert_from_packaged_rules(
            data=_diann_v2().required_data_path(),
            level="peptidoform_ion",
            output=tmp_path / "out.h5ad",
            parameters_path=parameters,
            software=software,
            checks="standard",
        )

    assert selected == [expected]


def test_every_expected_conversion_failure_is_a_conversion_error() -> None:
    from apb2.parserV2.detect_document import RuleDetectionError
    from apb2.parserV2.parse_quant.axis_columns import AxisCoercionError
    from apb2.parserV2.parse_quant.data.layer_columns import StorageLabelError
    from apb2.parserV2.parse_quant.duplicates import AggregateTypeError, DuplicateCellError
    from apb2.parserV2.parse_quant.errors import (
        AmbiguousDialectError,
        ColumnComputationError,
        IncompatibleSourceError,
    )
    from apb2.parserV2.parse_quant.fragments import PackedLengthError
    from apb2.parserV2.parse_quant.modifications import (
        PackedSiteMismatchError,
        UnknownModificationError,
    )
    from apb2.parserV2.parse_quant.parser import CanonicalKeyCollisionError
    from apb2.parserV2.prepare_source import InputPreparationError

    expected = (
        AggregateTypeError,
        AmbiguousDialectError,
        AxisCoercionError,
        CanonicalKeyCollisionError,
        ColumnComputationError,
        DuplicateCellError,
        IncompatibleSourceError,
        InputPreparationError,
        PackedLengthError,
        PackedSiteMismatchError,
        RuleDetectionError,
        StorageLabelError,
        UnknownModificationError,
    )

    assert all(issubclass(error, public_api.ConversionError) for error in expected)


def test_an_unreadable_rule_file_is_a_conversion_error(tmp_path: Path) -> None:
    rule = tmp_path / "rule.json"
    rule.write_text("{not json", encoding="utf-8")

    with pytest.raises(public_api.ConversionError, match="cannot read rule file"):
        ParseRuleCompiler.from_rule(_diann_v2().required_data_path(), rule)


def test_unexpected_subsystem_failure_remains_visible(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_compile(*_arguments: object, **_keywords: object) -> Never:
        raise RuntimeError("implementation defect")

    monkeypatch.setattr(ParseRuleCompiler, "from_rule", fail_compile)

    with pytest.raises(RuntimeError, match="implementation defect"):
        conversion_application.convert_from_rule_config(
            data=_diann_v2().required_data_path(),
            level="peptidoform_ion",
            output=tmp_path / "out.h5ad",
            rule_config=_diann_v2().parser_v2_path,
            parameters_path=None,
            software=None,
            checks="standard",
        )


def test_duplicate_packaged_matches_are_reported_as_ambiguous(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pair = _diann_v2()
    data = pair.required_data_path()
    document = load_rule_document(pair.parser_v2_path)
    parameters = parse_params(_parameter_file(pair), software="diann")

    def duplicate_document(
        _vendors: frozenset[str] | None = None,
        *,
        parameter_file: Literal["required", "none"] | None = None,
    ) -> tuple[object, ...]:
        assert parameter_file == "required"
        return (document, document)

    monkeypatch.setattr(detection_module, "_packaged_documents", duplicate_document)

    with pytest.raises(AmbiguousRuleError, match="several packaged documents"):
        detect_rule_documents(parameters, SingleFile(path=data), LEVELS)


def _selected_documents(parameters: Parameters, data: Path) -> set[Path]:
    detected = detect_rule_documents(parameters, SingleFile(path=data), LEVELS)
    return {selection.document.path for selection in detected.levels}


@pytest.mark.parametrize(
    ("key", "version"),
    (
        ("diann/v1_7", "1.0.0"),
        ("diann/v1_7", "1.7.16"),
        ("diann/v1_8", "1.8.0"),
        ("diann/v1_8", "1.9.2"),
    ),
)
def test_diann_v1_rule_ranges_are_disjoint(key: str, version: str) -> None:
    pair = next(candidate for candidate in document_pairs() if candidate.key == key)
    fixture_dir = committed_dir(key)
    data = committed_sample(key)
    assert fixture_dir is not None
    assert data is not None
    parameters = parse_params(fixture_dir / "param_0..txt", software="diann").model_copy(
        update={"software_version": version}
    )

    assert _selected_documents(parameters, data) == {pair.parser_v2_path}


@pytest.mark.parametrize("suffix", (".txt", ".tsv"))
def test_diann_v1_9_delimited_extensions_remain_accepted(
    tmp_path: Path,
    suffix: str,
) -> None:
    pair = next(candidate for candidate in document_pairs() if candidate.key == "diann/v1_8")
    fixture_dir = committed_dir("diann/v1_8")
    source = committed_sample("diann/v1_8")
    assert fixture_dir is not None
    assert source is not None
    data = tmp_path / f"input{suffix}"
    shutil.copyfile(source, data)
    parameters = parse_params(fixture_dir / "param_0..txt", software="diann")

    assert _selected_documents(parameters, data) == {pair.parser_v2_path}


def test_diann_v1_9_parquet_produces_available_levels(tmp_path: Path) -> None:
    fixture_dir = committed_dir("diann/v1_8")
    data = committed_sample("diann/v2")
    assert fixture_dir is not None
    assert data is not None
    target = tmp_path / "converted.h5mu"

    result = convert_all_from_packaged_rules(
        data=data,
        output=target,
        parameters_path=fixture_dir / "param_0..txt",
        software="diann",
        checks="standard",
    )

    assert [level.level for level in result.levels] == ["peptidoform_ion", "protein"]
    assert "Ms1_Normalised" in result.levels[0].layer_names
    assert list(formats.read_parsed_levels(target).levels) == ["peptidoform_ion", "protein"]


def test_spectronaut_v21_selects_its_dedicated_rule() -> None:
    """Spectronaut 21 writes library q-values 19 and 20 never write, so it has its own rule."""
    key = "spectronaut/v21"
    pair = next(candidate for candidate in document_pairs() if candidate.key == key)
    fixture_dir = committed_dir(key)
    data = committed_sample(key)
    assert fixture_dir is not None
    assert data is not None
    parameters = parse_params(fixture_dir / "param_0..txt", software="spectronaut")

    assert _selected_documents(parameters, data) == {pair.parser_v2_path}


def test_spectronaut_nan_quantities_read_as_missing(tmp_path: Path) -> None:
    """Spectronaut writes ``NaN`` for a quantity it did not measure; the rules declare it missing."""
    key = "spectronaut/v21"
    source = committed_sample(key)
    folder = committed_dir(key)
    assert source is not None
    assert folder is not None
    report = pl.read_csv(source, separator="\t", infer_schema=False)
    report = report.with_columns(
        pl.when(pl.int_range(pl.len()) == 0)
        .then(pl.lit("NaN"))
        .otherwise(pl.col("FG.Quantity"))
        .alias("FG.Quantity")
    )
    path = tmp_path / "report.tsv"
    report.write_csv(path, separator="\t")
    compiler = ParseRuleCompiler.detect(
        path,
        folder / "param_0..txt",
        software="spectronaut",
        requested_levels=("peptidoform_ion",),
    )
    layer = compiler.compile().parse().levels["peptidoform_ion"].layers["FG_Quantity"].wide()
    values = pl.concat([layer[name] for name, dtype in layer.schema.items() if dtype.is_float()])

    assert values.is_nan().sum() == 0
    assert values.null_count() > 0


def test_source_only_rule_recognition_never_inspects_data_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pair = next(candidate for candidate in document_pairs() if candidate.key == "spectronaut")
    data = pair.required_data_path()

    def refuse_row_inspection(*_arguments: object) -> Never:
        raise AssertionError("rule recognition may inspect only source metadata and headers")

    monkeypatch.setattr(delimited_input, "_resolved_number_format", refuse_row_inspection)
    from apb2.parserV2.parse_rule_facade import ParseRuleFacade

    monkeypatch.setattr(ParseRuleFacade, "resolve_source", refuse_row_inspection)

    assert guess_packaged_software(SingleFile(path=data)) == "spectronaut"


def test_diann_fragments_take_their_labels_from_peptidoform_fragment_info_when_present(
    tmp_path: Path,
) -> None:
    """FragPipe's DIA-NN reports carry ``Fragment.Info``; DIA-NN's own reports do not."""
    source = committed_sample("diann/v1_8")
    folder = committed_dir("diann/v1_8")
    assert source is not None
    assert folder is not None
    report = pl.read_csv(source, separator="\t", infer_schema=False)
    values = pl.col("Fragment.Quant.Raw").str.strip_chars().str.strip_chars_end(";")
    labelled = report.with_columns(
        pl.when(values.is_null() | (values == ""))
        .then(None)
        .otherwise(
            values.str.split(";")
            .list.eval(pl.format("y{}^1/100.0", pl.int_range(pl.len()) + 1))
            .list.join(";")
            + ";"
        )
        .alias("Fragment.Info")
    )
    labelled_path = tmp_path / "report.tsv"
    labelled.write_csv(labelled_path, separator="\t")

    def fragments(path: Path) -> list[str]:
        compiler = ParseRuleCompiler.detect(
            path,
            folder / "param_0..txt",
            software="diann",
            requested_levels=("peptidoform_fragment",),
        )
        level = compiler.compile().parse().levels["peptidoform_fragment"]
        return level.var.frame.get_column("ProForma_fragment").to_list()

    positional = fragments(source)
    from_info = fragments(labelled_path)

    assert len(from_info) == len(positional)
    assert all(re.search(r"/frag_\d+$", name) for name in positional)
    assert all(re.search(r"/y\d+\^1$", name) for name in from_info)
