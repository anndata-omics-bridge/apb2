"""Shared fixtures over the documents Parser V2 packages.

Vendor exports are not committed. Point ``APB2_TEST_DATA`` at a downloaded corpus root —
the directory holding ``raw_file_db_downloaded.csv`` and ``json_dir/`` — to exercise the
tests that read a real header. Without it those tests skip, which is the normal state of a
fresh checkout and of CI.
"""

from __future__ import annotations

import csv
import gzip
import json
import os
import re
import tempfile
import zipfile
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path
from typing import cast

import polars as pl
import pytest

from apb2.parserV2.parse_quant.data.parsed import JsonValue, ParsedLevel, ParsedLevels
from apb2.parserV2.parse_quant.excel_input import sheet_header
from apb2.parserV2.parse_quant.io.formats import write_parsed_levels
from apb2.parserV2.parse_quant.parameters.source import Folder, SingleFile
from apb2.parserV2.parse_rule_facade import ParseRuleFacade
from apb2.parserV2.prepare_source import PreparationInputs
from apb2.parserV2.vendor_parse_rules.document import (
    RuleDocument,
    RuleNotApplicable,
    SearchParameterEvidence,
)
from apb2.parserV2.vendor_parse_rules.loader import PACKAGED as PARSER_V2_PACKAGED
from apb2.parserV2.vendor_parse_rules.loader import load_rule_document
from apb2.parserV2.vendor_parse_rules.schema.base import QuantificationLevel
from parserV2.rule_inventory import document_key
from parserV2.vendor_params.proteobench_params import apb_software_name

_TEXT_DELIMITERS = ("\t", ",", ";")

SEARCH_EVIDENCES = (
    SearchParameterEvidence(acquisition_method="unknown", combine_charge_states=None),
    SearchParameterEvidence(acquisition_method="DDA", combine_charge_states=False),
    SearchParameterEvidence(acquisition_method="DIA", combine_charge_states=True),
)
"""Enough evidence to admit every packaged level's gate at least once."""


DATA_DIR = Path(__file__).resolve().parent / "data"
"""Committed per-rule artifacts: header snapshot, ~500-row sample, conversion expectations."""

TABLE_FIXTURES: dict[tuple[str, QuantificationLevel], str] = {
    ("fragpipe", "peptidoform"): "fragpipe_modified_peptide",
    ("maxquant_wide", "peptidoform_ion"): "maxquant",
    ("maxquant_wide", "peptidoform"): "maxquant_modificationspecificpeptides",
    ("maxquant_wide", "peptide"): "maxquant_peptides",
    ("maxquant_wide", "protein"): "maxquant_proteingroups",
}
"""Separate input fixtures belonging to one consolidated rule document, not rule aliases."""


def committed_dir(key: str) -> Path | None:
    """The committed artifact folder of one rule key, when the package carries it."""
    found = DATA_DIR / key
    return found if (found / "expected.json").exists() else None


def committed_params(key: str) -> tuple[Path, ...] | None:
    """The parameter files one rule key's ``expected.json`` names; ``None`` when it names none."""
    folder = committed_dir(key)
    assert folder is not None
    record = json.loads((folder / "expected.json").read_text(encoding="utf-8"))
    return tuple(folder / name for name in cast("list[str]", record["params"])) or None


def _committed_header(key: str) -> tuple[str, ...] | None:
    """The committed header snapshot of one rule key: one column name per line."""
    folder = committed_dir(key)
    if folder is None:
        return None
    return tuple((folder / "header.txt").read_text(encoding="utf-8").splitlines())


@cache
def _decompression_root() -> Path:
    """One per-session directory holding decompressed committed samples."""
    return Path(tempfile.mkdtemp(prefix="apb2-committed-samples-"))


@cache
def committed_sample(key: str) -> Path | None:
    """The committed sample of one rule key as a readable file, decompressed when needed.

    A sample with companion tables is returned as the folder holding it and its companions.
    """
    folder = committed_dir(key)
    if folder is None:
        return None
    record = json.loads((folder / "expected.json").read_text(encoding="utf-8"))
    stored = folder / str(record["sample"])
    if stored.suffix != ".gz":
        return stored
    target = _decompression_root() / key.replace("/", "__") / stored.stem
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(gzip.decompress(stored.read_bytes()))
    companions = [folder / str(name) for name in record.get("companions", ())]
    for companion in companions:
        (target.parent / companion.stem).write_bytes(gzip.decompress(companion.read_bytes()))
    return target.parent if companions else target


@cache
def corpus_root() -> Path | None:
    """The Fixture Manager store named by ``APB2_TEST_DATA``, when it carries ``downloads.csv``."""
    named = os.environ.get("APB2_TEST_DATA")
    if not named:
        return None
    root = Path(named).expanduser().resolve()
    return root if (root / "downloads.csv").exists() else None


def _cached_exports(software_name: str, version_pattern: str) -> tuple[Path, ...]:
    """Every downloaded export of one software whose version the pattern admits."""
    root = corpus_root()
    if root is None:
        return ()
    found: list[Path] = []
    with (root / "downloads.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if (
                apb_software_name(row["software_name"]) != software_name
                or row.get("status") != "ok"
            ):
                continue
            if not re.search(version_pattern, row["software_version"]):
                continue
            path = root / row["input_file_path"]
            if path.exists():
                found.append(path)
    return tuple(found)


def _document_admits(document: RuleDocument, header: tuple[str, ...]) -> bool:
    """Whether any declared level of the document accepts this header."""
    for level in document.levels:
        for evidence in SEARCH_EVIDENCES:
            try:
                facade = ParseRuleFacade(document, level, evidence)
            except RuleNotApplicable:
                continue
            if facade.working_parameters.accepts_header(header):
                return True
    return False


@cache
def _admitted_export(parser_v2_path: Path) -> Path | None:
    """The first cached export of this vendor whose header the document itself admits.

    The corpus stores every export as ``input_file.txt``, so software name and version alone
    cannot separate two tables of one vendor — MaxQuant ``evidence.txt`` versus
    ``peptides.txt``. The document's own header predicate makes that distinction.
    """
    document = load_rule_document(parser_v2_path)
    for path in _cached_exports(document.software_name, document.software_version_pattern):
        if _document_admits(document, _header_of(path)):
            return path
    return None


def _delimited_header(path: Path, delimiters: tuple[str, ...]) -> tuple[str, ...]:
    """Read only the header row, taking the delimiter that splits it into most columns."""
    best: tuple[str, ...] = ()
    for delimiter in delimiters:
        names = tuple(
            pl.scan_csv(
                path,
                separator=delimiter,
                infer_schema_length=0,
                encoding="utf8-lossy",
                truncate_ragged_lines=True,
            )
            .collect_schema()
            .names()
        )
        if len(names) > len(best):
            best = names
    return best


def _header_of(path: Path) -> tuple[str, ...]:
    """The column names one cached export carries, without reading its rows."""
    if zipfile.is_zipfile(path):
        return sheet_header(path, "Quantified peptide ions")
    suffix = path.suffix.lower()
    if suffix == ".parquet":
        return tuple(pl.read_parquet_schema(path))
    if suffix == ".csv":
        return _delimited_header(path, (",",))
    if suffix == ".tsv":
        return _delimited_header(path, ("\t",))
    if suffix == ".txt":
        return _delimited_header(path, _TEXT_DELIMITERS)
    return ()


@dataclass(frozen=True)
class PackagedDocument:
    """One vendor document Parser V2 packages, and the cached export it describes."""

    key: str
    parser_v2_path: Path
    sample_key: str

    def data_path(self) -> Path | None:
        """A real readable export: the corpus one when admitted, else the committed sample."""
        found = _admitted_export(self.parser_v2_path)
        return found if found is not None else committed_sample(self.sample_key)

    def required_data_path(self) -> Path:
        """The cached real export, skipping the test when the corpus carries none."""
        found = self.data_path()
        if found is None:
            pytest.skip(f"no downloaded export for {self.key}; set APB2_TEST_DATA")
        return found

    def header(self) -> tuple[str, ...]:
        """The header of a real export: the corpus one when admitted, else the snapshot.

        A test that asks for a header cannot run without one: returning an empty header
        instead would let the test proceed and fail on a fact about the corpus rather than
        about the code under test.
        """
        document = load_rule_document(self.parser_v2_path)
        level: QuantificationLevel = next(
            level
            for level in document.levels
            if TABLE_FIXTURES.get((self.key, level), self.key) == self.sample_key
        )
        preparation = document.preparation(level)
        if preparation is not None:
            data = self.required_data_path()
            source = Folder(data) if data.is_dir() else SingleFile(data)
            prepared = PreparationInputs.identify(source, preparation).prepare(data)
            return tuple(prepared.frame.columns)
        found = _admitted_export(self.parser_v2_path)
        if found is not None:
            return _header_of(found)
        committed = _committed_header(self.sample_key)
        if committed is None:
            pytest.skip(f"no export or committed header for {self.key}; set APB2_TEST_DATA")
        return committed

    def first_admitted_facade(self, level: QuantificationLevel | None = None) -> ParseRuleFacade:
        """The facade for one level under whichever search-parameter evidence its gate admits."""
        document = load_rule_document(self.parser_v2_path)
        chosen = level if level is not None else document.levels[0]
        for evidence in SEARCH_EVIDENCES:
            try:
                return ParseRuleFacade(document, chosen, evidence)
            except RuleNotApplicable:
                continue
        raise AssertionError(f"no evidence admits {self.key}/{chosen}")


def document_pairs() -> tuple[PackagedDocument, ...]:
    """Every document Parser V2 packages, in packaged order."""
    return tuple(
        PackagedDocument(key=document_key(path), parser_v2_path=path, sample_key=document_key(path))
        for path in PARSER_V2_PACKAGED
    )


def level_pairs() -> tuple[tuple[PackagedDocument, QuantificationLevel], ...]:
    """Every ``(document, level)`` Parser V2 declares, in packaged order."""
    return tuple(
        (
            replace(document, sample_key=TABLE_FIXTURES.get((document.key, level), document.key)),
            level,
        )
        for document in document_pairs()
        for level in load_rule_document(document.parser_v2_path).levels
    )


def parse_section(uns: dict[str, JsonValue], section: str) -> dict[str, JsonValue]:
    """One section of a stored parse record, such as ``provenance`` or ``result``."""
    value = uns[section]
    assert isinstance(value, dict)
    return value


def search_parameters_record(uns: dict[str, JsonValue]) -> dict[str, JsonValue]:
    """The parameter-file record a conversion stores in its root parse provenance."""
    return parse_section(parse_section(uns, "provenance"), "search_parameters")


def input_files(uns: dict[str, JsonValue]) -> list[dict[str, JsonValue]]:
    """The records of the files a conversion read, from its root parse provenance."""
    records = parse_section(uns, "provenance")["input_files"]
    assert isinstance(records, list)
    assert all(isinstance(record, dict) for record in records)
    return cast(list[dict[str, JsonValue]], records)


def write_level(parsed: ParsedLevel, target: Path) -> None:
    """Write one parsed level as a one-level result in the format the target path names."""
    provenance = parsed.uns["provenance"]
    assert isinstance(provenance, dict)
    level = json.loads(str(provenance["rule_json"]))["quantification_level"]
    assert isinstance(level, str)
    write_parsed_levels(ParsedLevels(levels={level: parsed}, uns={}), target)
