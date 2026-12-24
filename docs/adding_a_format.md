# Add a vendor format

## Contribute a rule

You need only an installed apb2 and your table. You do not have to clone apb2 or any other repository.

1. Write one `rules.json`; start from the [packaged rule](https://github.com/anndata-omics-bridge/apb2/tree/main/src/apb2/parserV2/vendor_parse_rules/documents) closest to your table. [How rules-driven conversion works](rule-based.md) explains the fields
2. Run it: `apb2 convert table.tsv peptidoform_ion --rule-config rules.json --output result`
3. Compare the result with your table
4. Send the rule, a small sample of the table and the parameter file in an [issue](https://github.com/anndata-omics-bridge/apb2/issues)

The maintainers do the rest. If you work with an AI agent, give it the [contribute-parse-rule skill](https://github.com/anndata-omics-bridge/apb2/blob/main/skills/contribute-parse-rule/SKILL.md), which covers these four steps in detail.

## Package a rule (maintainers)

A single-table format needs no Python. These steps turn a rule that converts with `--rule-config` into a packaged, detected format. Steps 4, 7 and 8 use apb-studio and apb-catalog, cloned next to apb2.

1. Place `rules.json` under `src/apb2/parserV2/vendor_parse_rules/documents/`
2. Make its header signature unique within the vendor
3. Add it to `catalog.json`
4. Update the test inventory; commit a sample
5. Parameter parser: only for a new grammar
6. Add rows to [Supported software and formats](supported_software.md)
7. Update apb-catalog
8. Run `make format`, which lays out the rule file, then `make check` and the routine corpus

Worked example: synthetic ToyQuant, two versions. Files and commands ran as shown; log lines shortened.

## 1. Place the document

```text
src/apb2/parserV2/vendor_parse_rules/documents/
├── sage/rules.json        # one document for every version
└── toyquant/
    ├── v1/rules.json      # one document per version
    └── v2/rules.json
```

- Discovered: `documents/<folder>/rules.json` and `documents/<folder>/v<suffix>/rules.json`; any other path is silently ignored
- Folder name: free; `--software` matches `software_name` lowercased, alphanumerics only (`DIA-NN` → `diann`)
- Required: `schema_version`, `file_version`, `software_name`, `software_version_pattern`, `hierarchy`, `parameter_file` (`"required"`, or `"none"` where the tool writes none, as `pb_custom`); per table `input.shape`, `input.extensions`, `base` opening with its `defaults`, `levels`; for every level `measurements.repeated_cells`
- Real choices are written, in the table's `defaults` or on the entry; an entry writes only the values that differ from its table's ([Table defaults](rule-based.md#table-defaults))
- Placement: a value per run and feature is a layer, a value per run alone an `obs` column, and a value per feature, experiment-wide or from the spectral library, a `var` column. Decide from the tool's documentation and the data, not from one dataset

```json title="toyquant/v1/rules.json"
{
  "schema_version": "0.11",
  "file_version": "1",
  "software_name": "ToyQuant",
  "software_version_pattern": "^1\\.",
  "hierarchy": "lfq",
  "parameter_file": "required",
  "tables": [
    {
      "input": {
        "shape": "long",
        "extensions": [".tsv"],
        "without_parameter_file": {
          "forbidden_columns": ["Gene Name"],
          "acquisition_method": {"otherwise": "unknown"}
        }
      },
      "base": {
        "defaults": {
          "var": {"type": "string", "required": true, "per_feature": "first"},
          "obs": {"type": "string", "required": true},
          "layers": {"encoding_mode": "numeric", "type": "number", "required": false}
        }
      },
      "levels": {
        "protein": {
          "axis": {"obs_keys": ["Run"], "var_keys": ["Protein"]},
          "measurements": {
            "primary_layer": "Abundance",
            "repeated_cells": {"mode": "error"},
            "layers": [
              {
                "name": "Abundance",
                "source": "Abundance",
                "roles": ["abundance"],
                "missing_values": ["<=0"]
              }
            ]
          },
          "columns": {
            "obs": [{"name": "Run", "source": "Run Name"}],
            "var": [
              {
                "name": "Protein",
                "source": "Protein Accession",
                "roles": ["protein_assignment", "fasta_accessions"]
              },
              {"name": "apb_Decoy", "how": "unmarked"},
              {"name": "apb_Contaminant", "how": "unmarked"}
            ]
          }
        }
      }
    }
  ]
}
```

ToyQuant 2.x adds a `Gene Name` column:

```diff title="toyquant/v1/rules.json → toyquant/v2/rules.json"
-  "software_version_pattern": "^1\\.",
+  "software_version_pattern": "^2\\.",
 ...
-        "extensions": [".tsv"],
-        "without_parameter_file": {
-          "forbidden_columns": ["Gene Name"],
-          "acquisition_method": {"otherwise": "unknown"}
-        }
+        "extensions": [".tsv"]
 ...
-            {"name": "Protein", "source": "Protein Accession", "roles": ["protein_assignment", "fasta_accessions"]}
+            {"name": "Protein", "source": "Protein Accession", "roles": ["protein_assignment", "fasta_accessions"]},
+            {"name": "Gene", "source": "Gene Name"}
```

## 2. Make recognition unambiguous

```tsv title="toy_v1.tsv"
Protein Accession	Run Name	Abundance
P1	a	10
P1	b	11
P2	a	20
P2	b	0
```

```tsv title="toy_v2.tsv"
Protein Accession	Gene Name	Run Name	Abundance
P1	G1	a	10
P1	G1	b	11
P2	G2	a	20
P2	G2	b	0
```

```text
$ apb2 convert toy_v1.tsv protein --software toyquant --output toy_v1
detected level=protein rule=toyquant/v1/rules.json
vendor=toyquant software_version=missing
level=protein shape=(2, 2) layers=['Abundance']
wrote toy_v1.h5ad
$ apb2 convert toy_v2.tsv protein --software toyquant --output toy_v2
detected level=protein rule=toyquant/v2/rules.json
```

A document accepts a file whose header holds every required `source` and required layer source. Each level must match exactly one document:

| Call | Documents tried | Chosen by |
| --- | --- | --- |
| `--params P` | the one vendor whose parameter-bearing documents accept the header | parsed version against `software_version_pattern` (`re.search`), then header |
| `--params P --software S` | vendor `S`, plus the parameter file's `quantification_software` | version, then header |
| `--software S` | vendor `S`, every version | header, then `input.without_parameter_file` |
| `--rule-config R` | `R` only | — |

Without v1's `without_parameter_file`, a 2.x file also satisfies v1:

```text
$ apb2 convert toy_v2.tsv protein --software toyquant
ERROR level 'protein' matches several packaged documents: ['…/toyquant/v1/rules.json', '…/toyquant/v2/rules.json']
```

- `without_parameter_file`: `--software` route only; see [column evidence without a parameter file](rule-based.md#column-evidence-without-a-parameter-file)
- Version patterns: no overlap where headers overlap
- Generic signatures (one `Proteins` column, catch-all wide regex): other vendors' files turn ambiguous under `--params` alone

## 3. Register the category

```json title="src/apb2/parserV2/vendor_parse_rules/catalog.json"
    {"rule": "toyquant/v1/rules.json", "categories": ["DDA"]},
    {"rule": "toyquant/v2/rules.json", "categories": ["DDA"]},
```

`DDA`, `DIA`, or both; `[]` needs a `"reason"`. Missing line:

```text
ValueError: rule catalogue differs from packaged rules: missing=['toyquant/v1/rules.json'], unknown=[]
```

## 4. Update the test inventory

| File | ToyQuant change |
| --- | --- |
| `tests/parserV2/rule_inventory.py` | `EXPECTED_DOCUMENT_COUNT` +2, `EXPECTED_LEVEL_COUNT` +2 |
| `tests/parserV2/test_rule_package.py` | `test_both_rule_shapes_are_represented_by_the_packaged_generation`: `LongRule` count +2, `"error"` mode count +2; a non-primary `abundance` layer also goes into `_NON_PRIMARY_ABUNDANCE` |
| `tests/parserV2/test_schema_input.py` | `EXPECTED_EXTENSIONS`: `"toyquant/v1": [".tsv"]`, `"toyquant/v2": [".tsv"]` |
| `tests/parserV2/data/toyquant/v1/` and `v2/` | `sample.tsv` (the tables above), `header.txt` (one column name per line), `expected.json` |

```json title="tests/parserV2/data/toyquant/v1/expected.json"
{
  "sample": "sample.tsv",
  "params": [],
  "levels": {
    "protein": {"observations": 2, "variables": 2, "layers": ["Abundance"]}
  }
}
```

Real export: add it to the Fixture Manager store, run `.venv/bin/python scripts/make_test_samples.py ../apb_studio/test_data_download`, commit only the new folder.

## 5. Parameter parser: only for a new grammar

Skip when [registry.py](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_params/registry.py) already parses the vendor's parameter file.

```python title="src/apb2/parserV2/vendor_params/parsers/toyquant.py"
"""ToyQuant parameter-file parser: one ``key = value`` pair per line."""

from __future__ import annotations

from pathlib import Path
from typing import IO

from apb2.parserV2.vendor_params.parsers.shared.common import read_text
from apb2.parserV2.search_parameters.model import Parameters


def extract_params(source: Path | IO[bytes] | IO[str]) -> Parameters:
    """Parse a ToyQuant parameter file."""
    lines = read_text(source).splitlines()
    values = dict(line.split(" = ", 1) for line in lines if " = " in line)
    return Parameters(software_name="ToyQuant", software_version=values["version"])
```

```python title="src/apb2/parserV2/vendor_params/registry.py"
from apb2.parserV2.vendor_params.parsers.toyquant import extract_params as _toyquant_extract

_toyquant_parse = _single_source("ToyQuant", _toyquant_extract)

_REGISTRY: dict[str, ParseFn] = {
    # ...
    "toyquant": _toyquant_parse,
}
```

```text
$ printf 'version = 2.1\n' > toy.params
$ apb2 convert toy_v2.tsv protein --params toy.params
detected level=protein rule=toyquant/v2/rules.json
vendor=toyquant software_version=2.1
```

- `.importlinter`: add `toyquant` to the exhaustive parser layer
- `software_name`: the rule's slug, or version selection is skipped
- Parameter software ≠ result software: FragPipe parameters set `quantification_software="DIA-NN"` and its version, which select a DIA-NN result rule
- Tests: `tests/parserV2/vendor_params/`

## 6. Document support

- [supported_software.md](supported_software.md): one row per document in both tables
- [rule-coverage.md](rule-coverage.md): hand-written; only for a new schema capability

## 7. Update apb-catalog

apb-catalog's CSV tables under `src/apb_catalog/data/` list the software versions APB2 has a rule for (`versions.csv`). apb-catalog installs `../apb2`; until it is updated, its `make check` fails `test_versions_match_apb2s_packaged_rules`.

- New or changed `software_version_pattern`: a converted result stores the pattern, and apb-catalog looks fields up by it. Widening an existing rule from 22–23 to 22–25 therefore breaks every lookup for that software until apb-catalog follows, so change both together
- Give the pattern a short label in `VERSION_LABELS` in apb-catalog's `scripts/versions.py` and an example version in `SAMPLE_VERSIONS` in its `scripts/build_bundle.py`
- Second rule for the same software: entries with version `*` in `fields.csv` now apply to it too. Limit an entry to one version label where the new table lacks its column
- `make versions`: rewrites `versions.csv` from APB2's packaged rules
- New vendor: name APB2's columns for it in `apb_alpha` (`fields.csv`) only where an application reads them; other sets need no rows
- `make docs-tables`: regenerates the Sets page
- Details: [Maintaining](https://anndata-omics-bridge.github.io/apb-catalog/maintaining/)

## 8. Verify

```bash
make check                                              # apb2, then apb-catalog
cd ../apb_studio
uv run corpus run routine convert            # report the datasets it logs
uv run corpus run routine convert --no-force --dry-run  # must schedule zero jobs
```

Routine corpus: existing vendors still convert. Committed sample: the new format converts.

## Boundaries

- Single table: declarative; [What a rule document covers](rule-coverage.md) stays in `rules.json`
- `prepare`: only for several physical tables, files or sheets of one workbook (MaxQuant, AlphaDIA 1.12, MSAngel), or rows that are no hierarchy level; needs Python in `joins/` and a new `prepare.how`, so plan first. The hook only combines tables; `prepare_source.py` reads them, and a hook that reads workbook sheets is registered there with their names, while its table declares no `sheet_name`. A file apb2 cannot read as one table, such as mzTab, gets its own table reader there (`_MzTabTable`); a hook may fold rows repeated once per protein into one row, listing the values they disagree on
- Python for duplicate repair, column normalization, or other single-table quirks: never
