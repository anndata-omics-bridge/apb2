"""ProlineStudio workbooks: input errors are ``ParamsError``s; the version is optional."""

from __future__ import annotations

import io
import re
from collections.abc import Callable
from importlib.util import find_spec
from pathlib import Path
from typing import IO
from xml.sax.saxutils import escape
from zipfile import ZipFile

import pytest

from apb2.parserV2.vendor_params.parsers.prolinestudio import extract_params
from apb2.parserV2.vendor_params.parsers.shared.errors import ParamsError

pytestmark = pytest.mark.skipif(
    find_spec("python_calamine") is None, reason="needs pip install 'apb2[excel]'"
)

TEMPLATE = Path(__file__).resolve().parents[1] / "data" / "prolinestudio" / "sample.txt"
PROTEOBENCH_PARAMS = Path(__file__).resolve().parent / "params"
GZIP = Path(__file__).resolve().parents[1] / "data" / "i2masschroq" / "sample.txt.gz"

_SHEET_MEMBERS = {
    "Search settings and infos": "xl/worksheets/sheet1.xml",
    "Import and filters": "xl/worksheets/sheet2.xml",
    "Quant config": "xl/worksheets/sheet3.xml",
    "Dataset statistics and infos": "xl/worksheets/sheet4.xml",
}
_ROW = re.compile(r'<row r="(\d+)">(.*?)</row>')

type Source = Path | IO[bytes]
type Build = Callable[[Path], Source]


def _rewritten(directory: Path, member: str, rewrite: Callable[[str], str]) -> Path:
    """Copy the template workbook into ``directory`` with one XML member rewritten."""
    path = directory / "workbook.xlsx"
    with ZipFile(TEMPLATE) as template, ZipFile(path, "w") as workbook:
        for entry in template.infolist():
            content = template.read(entry)
            if entry.filename == member:
                content = rewrite(content.decode()).encode()
            workbook.writestr(entry, content)
    return path


def _row(sheet: str, label: str, cells: tuple[str, ...] | None) -> Build:
    """Replace the sheet's row labelled ``label`` by text ``cells``; ``None`` drops the row."""

    def rewrite(xml: str) -> str:
        assert f"<t>{label}</t>" in xml, f"{sheet} has no {label!r} row"

        def replace(match: re.Match[str]) -> str:
            if f"<t>{label}</t>" not in match.group(2):
                return match.group(0)
            if cells is None:
                return ""
            number = match.group(1)
            row = "".join(
                f'<c r="{column}{number}" t="inlineStr"><is><t>{escape(text)}</t></is></c>'
                for column, text in zip("ABCD", cells, strict=False)
            )
            return f'<row r="{number}">{row}</row>'

        return _ROW.sub(replace, xml)

    def build(directory: Path) -> Source:
        return _rewritten(directory, _SHEET_MEMBERS[sheet], rewrite)

    return build


def _without_sheet(sheet: str) -> Build:
    """Rename the sheet, so the workbook lacks it."""

    def build(directory: Path) -> Source:
        return _rewritten(
            directory,
            "xl/workbook.xml",
            lambda xml: xml.replace(f'name="{sheet}"', 'name="Renamed"'),
        )

    return build


def _file(path: Path) -> Build:
    def build(directory: Path) -> Source:
        return path

    return build


def _bytes(content: bytes) -> Build:
    def build(directory: Path) -> Source:
        return io.BytesIO(content)

    return build


@pytest.mark.parametrize(
    ("make", "message"),
    [
        pytest.param(
            _row("Import and filters", "psm_filter_expected_fdr", None),
            "lack the 'psm_filter_expected_fdr' row",
            id="missing FDR row",
        ),
        pytest.param(
            _row("Import and filters", "psm_filter_2", None),
            "lack the 'psm_filter_2' row",
            id="missing length filter row",
        ),
        pytest.param(
            _row("Search settings and infos", "enzymes", None),
            "not a ProlineStudio parameter workbook",
            id="missing search setting",
        ),
        pytest.param(
            _row(
                "Import and filters", "psm_filter_expected_fdr", ("psm_filter_expected_fdr", "one")
            ),
            "psm_filter_expected_fdr must be a number",
            id="text FDR",
        ),
        pytest.param(
            _row(
                "Search settings and infos", "max_missed_cleavages", ("max_missed_cleavages", "two")
            ),
            "max_missed_cleavages must be a number",
            id="text missed cleavages",
        ),
        pytest.param(
            _row(
                "Search settings and infos", "max_missed_cleavages", ("max_missed_cleavages", "inf")
            ),
            "max_missed_cleavages must be a finite number",
            id="infinite missed cleavages",
        ),
        pytest.param(
            _row(
                "Search settings and infos",
                "peptide_charge_states",
                ("peptide_charge_states", "any"),
            ),
            "peptide_charge_states names no charge",
            id="no charge",
        ),
        pytest.param(
            _row("Import and filters", "psm_filter_2", ("psm_filter_expected_fdr", "1")),
            "'psm_filter_expected_fdr' appears in more than one row",
            id="repeated row",
        ),
        pytest.param(
            _without_sheet("Import and filters"),
            "not a ProlineStudio workbook: .*Import and filters",
            id="missing filter sheet",
        ),
        pytest.param(
            _without_sheet("Quant config"),
            "not a ProlineStudio workbook: .*Quant config",
            id="missing quant sheet",
        ),
        pytest.param(
            _file(PROTEOBENCH_PARAMS / "DIANN_1.7.16.log.txt"),
            "not a ProlineStudio workbook",
            id="DIA-NN log",
        ),
        pytest.param(
            _bytes((PROTEOBENCH_PARAMS / "DIANN_1.7.16.log.txt").read_bytes()),
            "not a ProlineStudio workbook",
            id="DIA-NN log bytes",
        ),
        pytest.param(
            _file(PROTEOBENCH_PARAMS / "mqpar_maxdia.xml"),
            "not a ProlineStudio workbook",
            id="mqpar",
        ),
        pytest.param(_file(GZIP), "not a ProlineStudio workbook", id="gzip"),
        pytest.param(
            _bytes(b"\x00\x01\x02\xff" * 8), "not a ProlineStudio workbook", id="binary bytes"
        ),
    ],
)
def test_a_missing_or_malformed_field_is_a_params_error(
    make: Build, message: str, tmp_path: Path
) -> None:
    """An input error, not a KeyError, ValueError or calamine error escaping the parser."""
    with pytest.raises(ParamsError, match=message):
        extract_params(make(tmp_path))


@pytest.mark.parametrize(
    "make",
    [
        pytest.param(_without_sheet("Dataset statistics and infos"), id="no statistics sheet"),
        pytest.param(_row("Dataset statistics and infos", "version", None), id="no version row"),
    ],
)
def test_a_workbook_that_states_no_version_reads_as_none(make: Build, tmp_path: Path) -> None:
    params = extract_params(make(tmp_path))

    assert params.software_version is None
    assert params.search_engine == "Mascot"


@pytest.mark.parametrize(
    ("switch", "expected"),
    [("true", "Normalization enabled"), ("false", "No normalization")],
)
def test_the_peptide_normalization_switch_is_reported(
    switch: str, expected: str, tmp_path: Path
) -> None:
    make = _row("Quant config", "cross assignment", ("peptide stat apply normalization", switch))

    assert extract_params(make(tmp_path)).abundance_normalization_ions == expected


def test_a_workbook_without_the_normalization_row_reports_none(tmp_path: Path) -> None:
    assert extract_params(_file(TEMPLATE)(tmp_path)).abundance_normalization_ions is None
