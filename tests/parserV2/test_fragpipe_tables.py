"""Each FragPipe table converts through the rule that describes it.

FragPipe writes ``combined_ion.tsv`` and ``combined_modified_peptide.tsv`` with IonQuant, and
since FragPipe 25 ``combined_precursor.tsv`` with FragDIA. The tables share most of their
columns, so the header alone has to tell them apart.
"""

from __future__ import annotations

import gzip
from pathlib import Path

import polars as pl
import pytest

from apb2.api import ParseRuleCompiler
from apb2.parserV2.detect_document import RuleUnavailableError
from apb2.parserV2.parse_quant.data.parsed import ParsedLevel
from apb2.parserV2.vendor_parse_rules.schema.base import QuantificationLevel
from parserV2.fixtures import DATA_DIR, committed_sample, parse_section
from parserV2.rule_inventory import document_key

PARAMS = Path(__file__).parent / "vendor_params" / "params"
DDA_25 = PARAMS / "fragpipe_v25_DDA_LFQ-MBR.workflow"
FRAGDIA_25 = PARAMS / "fragpipe_v25_DIA_PredLib.workflow"
ENTRAPMENT_25 = PARAMS / "fragpipe_v25_DIA_entrapment_PredLib.workflow"

ION = "fragpipe"
MODIFIED_PEPTIDE = "fragpipe_modified_peptide"
PRECURSOR = "fragpipe/v25_fragdia"

_PRECURSOR_COLUMNS = (
    "Peptide Sequence",
    "Modified Sequence",
    "Prev AA",
    "Next AA",
    "Start",
    "End",
    "Peptide Length",
    "M/Z",
    "Charge",
    "Assigned Modifications",
    "Protein",
    "Protein ID",
    "Entry Name",
    "Gene",
    "Protein Description",
    "Mapped Genes",
    "Mapped Proteins",
    "Global Precursor Q Value",
)


def _sample(key: str) -> Path:
    source = committed_sample(key)
    assert source is not None
    return source


def _selected(compiler: ParseRuleCompiler) -> list[tuple[str, QuantificationLevel]]:
    """The rule document and level of every table the compiler recognized."""
    return [(document_key(item.document.path), item.level) for item in compiler.detection.levels]


def _precursor_table(folder: Path, modified_sequences: list[str], runs: list[str]) -> Path:
    """A ``combined_precursor.tsv`` holding one charge 2 precursor per modified sequence."""
    header = [*_PRECURSOR_COLUMNS, *(f"{run} Intensity" for run in runs)]
    lines = ["\t".join(header)]
    for row, modified in enumerate(modified_sequences):
        cells = {
            "Peptide Sequence": f"PEPTIDE{row}",
            "Modified Sequence": modified,
            "M/Z": str(400 + row),
            "Charge": "2",
            "Protein": f"sp|P{row:05}|TEST{row}_HUMAN",
            "Global Precursor Q Value": f"0.00{row}",
        } | {f"{run} Intensity": str(1000.5 + row) for run in runs}
        lines.append("\t".join(cells.get(column, "") for column in header))
    table = folder / "combined_precursor.tsv"
    table.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return table


def _parsed(table: Path, level: QuantificationLevel) -> ParsedLevel:
    """One level of a FragPipe table, recognized from its header alone."""
    return (
        ParseRuleCompiler.from_software(table, software="fragpipe").compile().parse().levels[level]
    )


@pytest.mark.parametrize(
    ("key", "workflow", "selected"),
    [
        pytest.param(
            PRECURSOR, FRAGDIA_25, (PRECURSOR, "peptidoform_ion"), id="FragDIA precursors, 25"
        ),
        pytest.param(ION, DDA_25, ("fragpipe", "peptidoform_ion"), id="IonQuant ions, 25"),
        pytest.param(
            MODIFIED_PEPTIDE,
            DDA_25,
            ("fragpipe", "peptidoform"),
            id="IonQuant modified peptides, 25",
        ),
        pytest.param(
            MODIFIED_PEPTIDE,
            PARAMS / "fragpipe_v22.workflow",
            ("fragpipe", "peptidoform"),
            id="IonQuant modified peptides, 22",
        ),
    ],
)
@pytest.mark.parametrize("hint", [None, "fragpipe"])
def test_a_fragpipe_table_selects_its_own_rule(
    key: str, workflow: Path, selected: tuple[str, QuantificationLevel], hint: str | None
) -> None:
    compiler = ParseRuleCompiler.detect(_sample(key), workflow, software=hint)

    assert compiler.detection.software == "fragpipe"
    assert _selected(compiler) == [selected]


@pytest.mark.parametrize(
    ("key", "selected"),
    [
        pytest.param(PRECURSOR, (PRECURSOR, "peptidoform_ion"), id="FragDIA precursors"),
        pytest.param(ION, ("fragpipe", "peptidoform_ion"), id="IonQuant ions"),
        pytest.param(
            MODIFIED_PEPTIDE, ("fragpipe", "peptidoform"), id="IonQuant modified peptides"
        ),
    ],
)
def test_a_fragpipe_table_is_recognized_from_its_header_alone(
    key: str, selected: tuple[str, QuantificationLevel]
) -> None:
    compiler = ParseRuleCompiler.from_software(_sample(key), software="fragpipe")

    assert _selected(compiler) == [selected]


@pytest.mark.parametrize("workflow", ["fragpipe_v22.workflow", "fragpipe_v23_noMBR.workflow"])
def test_a_fragdia_table_needs_a_fragpipe_25_workflow(workflow: str) -> None:
    """FragPipe wrote no ``combined_precursor.tsv`` before version 25."""
    with pytest.raises(RuleUnavailableError, match="no requested level is available"):
        ParseRuleCompiler.detect(_sample(PRECURSOR), PARAMS / workflow)


@pytest.mark.parametrize(
    ("key", "table", "level"),
    [
        pytest.param(ION, "combined_ion.tsv", "peptidoform_ion", id="ions"),
        pytest.param(
            MODIFIED_PEPTIDE, "combined_modified_peptide.tsv", "peptidoform", id="modified peptides"
        ),
    ],
)
def test_an_ionquant_sample_name_keeps_its_replicate_number(
    tmp_path: Path, key: str, table: str, level: QuantificationLevel
) -> None:
    """``IDHmut_1`` and ``IDHmut_2`` are two samples, not two halves of ``IDHmut``."""
    source = _sample(key)
    text = (
        gzip.decompress(source.read_bytes()).decode()
        if source.suffix == ".gz"
        else source.read_text(encoding="utf-8")
    )
    header, _, rows = text.partition("\n")
    columns = header.split("\t")
    suffix = " Spectral Count"
    runs = [column.removesuffix(suffix) for column in columns if column.endswith(suffix)]
    names = [f"{'IDHmut' if i < 2 else f'WT{i}'}_{i % 2 + 1}" for i in range(len(runs))]
    renamed = [
        next(
            (
                name + column[len(run) :]
                for run, name in zip(runs, names, strict=True)
                if column.startswith(f"{run} ")
            ),
            column,
        )
        for column in columns
    ]
    path = tmp_path / table
    path.write_text("\t".join(renamed) + "\n" + rows, encoding="utf-8")

    assert _parsed(path, level).obs.frame["sample"].to_list() == names


def test_the_committed_fragdia_sample_keeps_run_names_and_reports_no_decoy() -> None:
    """Without an ``Is Decoy`` column FragDIA wrote targets only."""
    level = _parsed(_sample(PRECURSOR), "peptidoform_ion")
    header = (DATA_DIR / PRECURSOR / "header.txt").read_text(encoding="utf-8").splitlines()
    runs = [name.removesuffix(" Intensity") for name in header if name.endswith(" Intensity")]

    assert "Is Decoy" not in header
    assert level.obs.frame["sample"].to_list() == runs
    assert not level.var.frame["apb_Decoy"].any()
    assert level.var.frame["Global_Precursor_Q_Value"].dtype == pl.Float64
    stored = parse_section(level.uns, "result")["unknown_mod_tokens"]
    assert stored == []


def test_fragdia_run_names_ending_in_a_replicate_number_stay_whole(tmp_path: Path) -> None:
    """FragDIA names a run's columns by the run, where IonQuant's tables append ``_1``."""
    table = _precursor_table(tmp_path, ["PEPTIDEK"], ["Sample_A_1", "Sample_A_2"])

    level = _parsed(table, "peptidoform_ion")

    assert level.obs.frame["sample"].to_list() == ["Sample_A_1", "Sample_A_2"]


@pytest.mark.parametrize(
    ("modified", "proforma"),
    [
        pytest.param("PEPTIDEK", "PEPTIDEK", id="unmodified"),
        pytest.param("PEPC(UniMod:4)TIDEK", "PEPC[UNIMOD:4]TIDEK", id="carbamidomethyl"),
        pytest.param("PEPM(UniMod:35)TIDEK", "PEPM[UNIMOD:35]TIDEK", id="oxidation"),
        pytest.param(
            "n(UniMod:1)M(UniMod:35)PEPC(UniMod:4)K",
            "[UNIMOD:1]-M[UNIMOD:35]PEPC[UNIMOD:4]K",
            id="N-terminal acetylation beside residue modifications",
        ),
        pytest.param(
            "PEPS(UniMod:21)K(UniMod:121)R",
            "PEPS[UNIMOD:21]K[UNIMOD:121]R",
            id="phosphorylation and GlyGly",
        ),
        pytest.param("n(UniMod:28)QPEPTIDEK", "[UNIMOD:28]-QPEPTIDEK", id="pyro-Glu from Q"),
        pytest.param("n(UniMod:27)EPEPTIDEK", "[UNIMOD:27]-EPEPTIDEK", id="pyro-Glu from E"),
        pytest.param("n[UniMod:1]PEPC[UniMod:4]K", "[UNIMOD:1]-PEPC[UNIMOD:4]K", id="brackets"),
        pytest.param("PEPTK(UniMod:259)R", "PEPTK[UniMod:259]R", id="unmapped tag kept"),
        pytest.param("PEPTIDEKc(UniMod:2)", "PEPTIDEK-[UniMod:2]", id="C-terminal tag kept"),
    ],
)
def test_fragdia_modifications_become_proforma(
    tmp_path: Path, modified: str, proforma: str
) -> None:
    # A second precursor keeps the table's columns from holding one value each.
    table = _precursor_table(tmp_path, [modified, "AAAAK"], ["run_a", "run_b"])

    var = _parsed(table, "peptidoform_ion").var.frame

    assert var["Modified_Sequence"].to_list() == [modified, "AAAAK"]
    assert var["ProForma_peptidoform"].to_list() == [proforma, "AAAAK"]
    assert var["ProForma_ion"].to_list() == [f"{proforma}/2", "AAAAK/2"]


def test_fragdia_decoys_are_the_rows_flagged_in_is_decoy(tmp_path: Path) -> None:
    """Rows of a FragDIA entrapment search that reported its decoys (``fragdia.report-decoys``)."""
    table = tmp_path / "combined_precursor.tsv"
    table.write_bytes(gzip.decompress((DATA_DIR / PRECURSOR / "decoys.tsv.gz").read_bytes()))
    source = pl.read_csv(table, separator="\t", infer_schema_length=0)
    flagged = source.filter(pl.col("Is Decoy") == "true")

    parsed = ParseRuleCompiler.detect(table, ENTRAPMENT_25).compile().parse()
    level = parsed.levels["peptidoform_ion"]
    var = level.var.frame
    decoys = var.filter(pl.col("apb_Decoy"))

    assert (source.height, flagged.height) == (40, 16)
    assert var.height == source.height
    assert sorted(decoys["Modified_Sequence"]) == sorted(flagged["Modified Sequence"])
    assert decoys["Protein"].str.starts_with("rev_").all()
    assert not var.filter(~pl.col("apb_Decoy"))["Protein"].str.starts_with("rev_").any()
    # FragDIA quantifies no decoy.
    intensities = level.layers["Intensity"].wide().filter(var["apb_Decoy"])
    assert intensities.null_count().row(0) == (decoys.height,) * level.obs.frame.height


def test_the_modified_peptide_table_keeps_maxlfq_apart_from_intensity() -> None:
    """``{sample} MaxLFQ Intensity`` is a layer of its own, not a sample named ``… MaxLFQ``."""
    level = _parsed(_sample(MODIFIED_PEPTIDE), "peptidoform")
    source = pl.read_csv(_sample(MODIFIED_PEPTIDE), separator="\t", infer_schema_length=0)
    runs = [name.removesuffix(" Spectral Count") for name in source.columns if " Spectral" in name]

    assert level.obs.frame["sample"].to_list() == runs
    assert level.primary_layer_name == "Intensity"
    for layer, suffix in (("Intensity", " Intensity"), ("MaxLFQ_Intensity", " MaxLFQ Intensity")):
        expected = source.select(
            pl.col(f"{run}{suffix}").cast(pl.Float64).replace(0.0, None) for run in runs
        )
        assert level.layers[layer].wide().rows() == expected.rows(), layer
    assert level.layers["Intensity"].wide().rows() != level.layers["MaxLFQ_Intensity"].wide().rows()
    assert level.layers["Spectral_Count"].wide().dtypes == [pl.Int64] * len(runs)
    assert set(level.layers["Match_Type"].wide().to_series(0).unique()) <= {0, 1, 2}


def test_the_modified_peptide_table_converts_without_maxlfq(tmp_path: Path) -> None:
    """IonQuant writes the MaxLFQ columns only when MaxLFQ is on."""
    source = pl.read_csv(_sample(MODIFIED_PEPTIDE), separator="\t", infer_schema_length=0)
    table = tmp_path / "combined_modified_peptide.tsv"
    source.drop(pl.selectors.ends_with(" MaxLFQ Intensity")).write_csv(table, separator="\t")

    level = _parsed(table, "peptidoform")

    assert list(level.layers) == ["Intensity", "Spectral_Count", "Match_Type"]
    assert level.var.frame.height == source.height
