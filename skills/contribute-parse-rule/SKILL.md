---
name: contribute-parse-rule
description: >-
  Write and check a parse rule (rules.json) that lets apb2 convert a proteomics result table it cannot read yet, or a new version of one it can, and hand it to the apb2 maintainers. Use this skill whenever someone wants to contribute a rule to apb2, add support for a search engine, quantification tool or new vendor table, gets "no matching packaged rule", "no requested level is available" or a sequence error from apb2 convert, or asks how to get their tool's output into AnnData with apb2. Needs only an installed apb2, not a clone. Packaging a finished rule inside the repository is maintainer work and not covered here.
---

# Contribute a parse rule

A rule is one JSON file that says which columns of a vendor table to read and what they mean. Writing one needs an installed apb2 and the table. It needs no Python code, no clone of apb2 and no other repository.

## What to deliver

1. `rules.json`, checked as in step 4
2. A small sample of the table: the real header and a few hundred rows that include every way a modification is written, missing values, and decoys if the tool reports them
3. The parameter file of the same run, if the tool writes one
4. The tool's version, and the questions that stayed open

Stop there. The maintainers do the packaging, tests, version detection, documentation and, where needed, the parser for the parameter file. The sample becomes public, so it must hold no confidential or patient data.

## 1. Try what exists

```bash
pip install apb2        # Python 3.13 or later
apb2 convert TABLE --software TOOL
```

If the tool is part of a suite, try the suite's name too, such as FragPipe for FragDIA. If it converts, check the result as in step 4; perhaps no new rule is needed. Then convert once more with the run's parameter file, `--params FILE`, because only that compares the tool's version with the rule's. "No matching packaged rule" means that no rule reads these columns. An error about a sequence or a value means that an existing rule accepts this header; note which one, because the maintainers have to tell the two tables apart.

If the table converts with `--software` but not with `--params`, the rule may only lack this version ("no requested level is available"), or apb2 cannot read the parameter file yet. Then write no rule. Hand over the sample, the parameter file, the version, the full error message and the checks from step 4.

## 2. Understand the table

Answer these from the header, some rows and the tool's documentation. The contributor often wrote the tool or uses it daily, so ask them what the files do not settle. A wrong guess about a column converts without an error and misleads everyone who uses the rule.

| Question | What it decides |
| --- | --- |
| What is one row: an ion, a peptidoform, a peptide, a protein? | the level, such as `peptidoform_ion` |
| One column per sample, or one row per sample? | `"shape": "wide"` or `"long"` |
| Which number is the abundance? Does 0 mean missing? | `primary_layer`, `"missing_values": ["<=0"]` |
| How are modifications written, on residues and on both termini? Is there a second notation, such as a mass where no UniMod entry exists? | `token_pattern`, `modification_map` |
| Is each q-value per run, or across all runs? | per run: a layer; across runs: a `var` column |
| Does the protein column name the group the tool inferred, or only proteins the peptide maps to? | role `protein_assignment`, or `fasta_accessions` alone. For a single leading or razor protein use `fasta_accessions` and list it as an open question |
| How does the tool itself mark decoys and contaminants? | `apb_Decoy`, `apb_Contaminant`. Names that come from the user's FASTA file, such as `Cont_`, are not the rule's job |
| Which columns are written only sometimes? | `"required": false` |

One dataset does not show whether a value varies per run. Use the documentation or ask.

If the rows are not one level, or the data needs several files joined, a rule alone cannot do it. Open an issue with the sample instead of working around it.

## 3. Write the rule

Copy the packaged rule closest to the table and change it. They are installed with apb2:

```bash
python -c "from importlib.resources import files; print(files('apb2') / 'parserV2/vendor_parse_rules/documents')"
```

| Table | Start from |
| --- | --- |
| Wide ion table, `C[57.0215]` | `fragpipe/rules.json` |
| Wide ion table, `C(+57.02)` | `peaks/rules.json` |
| Wide ion or peptidoform table, `[+42]-AC[+57.0215]K` | `sage/rules.json` |
| Wide ion table, `C(UniMod:4)` | `fragpipe/v25_fragdia/rules.json`; apb2 0.1.5 does not contain it, so take it from GitHub |
| Long table with ion, protein or gene rows, `C(UniMod:4)`, many q-values | `diann/v2/rules.json` |

Do not start from a rule with a `prepare` entry, such as MaxQuant's: it joins several files in Python.

With `uv tool install`, use the [rules on GitHub](https://github.com/anndata-omics-bridge/apb2/tree/main/src/apb2/parserV2/vendor_parse_rules/documents) instead. [How rules-driven conversion works](https://anndata-omics-bridge.github.io/apb2/rule-based/) explains every field, and [what a rule document covers](https://anndata-omics-bridge.github.io/apb2/rule-coverage/) lists what is possible.

- `software_name` and `software_version_pattern` name the same program. For a tool with its own releases, that is the tool, even when a suite started it: DIA-NN. For a tool the suite's version stands for, it is the suite: FragPipe 25 for FragDIA
- Include every column the table has, not only the ones needed now. apb2 leaves out empty ones itself. Text that differs per sample fits only if it takes a few fixed values: a factor layer, like `Match_Type` in `fragpipe/rules.json`. Leave out free text per sample and say so in the issue
- Check `sample_pattern` against real sample names, because a copied one can change them: some packaged rules remove a `DDA_` prefix or a `_raw` ending. `(?P<sample>.+)` keeps the whole name. `{sample} Intensity` also matches `run MaxLFQ Intensity`, which then counts as a sample of its own
- `required` columns decide which files the rule accepts. Require the ones that identify this table; mark the ones a version or an option may leave out as `"required": false`
- Keep `"repeated_cells": {"mode": "error"}` until you know why two rows describe the same feature and sample
- Let `software_version_pattern` match the versions you have seen, not all
- Map a modification only to the UniMod entry the tool means. Take the list from the tool's documentation, because a sample rarely contains all of them. apb2 knows only the entries in its [UniMod list](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_params/parsers/shared/unimod_registry.json); name the others in the issue
- Copied token patterns often fail at the termini: DIA-NN writes `(UniMod:1)AAK`, FragDIA writes `n(UniMod:1)AAK`
- Declare `apb_Decoy` and `apb_Contaminant` always, with `"how": "unmarked"` where the table marks none
- Add a `note` only where a reader would misunderstand the column, with the documentation page in `evidence_urls`

## 4. Run and check it

```bash
apb2 convert TABLE LEVEL --rule-config rules.json --output result
```

Leave out `--params`: a parameter file apb2 cannot read yet stops the conversion and says nothing about the rule.

A conversion without an error is not yet a correct one. apb2 keeps unknown modifications and reports them only in the result, so look there first:

```python
import json
import anndata as ad

result = ad.read_h5ad("result.h5ad")
parse = result.uns["LEVEL"]["apb"]["parse"]  # for example "peptidoform_ion"
for item in json.loads(parse["summary"]):
    print(item["status"], item["label"], item["value"])
print(parse["result"]["unknown_mod_tokens"])
```

Then compare the result with the raw table, read without apb2:

- **Size:** samples × distinct features, as counted in the table, with the sample names unchanged
- **Columns:** every header column is read by the rule or named in the issue. apb2 does not report columns a rule ignores
- **Values:** every layer equals its source column cell by cell, and missing cells are missing in both. The primary layer is `result.X`
- **Modifications:** recompute the m/z or mass from `ProForma_peptidoform` and the charge, or compare with a separate modification column. This finds wrong entries in `modification_map`
- **Proteins and flags:** protein lists, number of decoys, number of contaminants

For what the sample lacks, such as a C-terminal modification, decoys or an optional column, add a few made-up rows and convert them. Report what you compared and the numbers, and say what was tried only on made-up rows.

## 5. Hand it over

Open an [apb2 issue](https://github.com/anndata-omics-bridge/apb2/issues) with the files in one zip. Check the parameter file as well as the sample: it can hold folder names, user names or licence keys. Show the contributor the text and the files first, and post only after they agree.

```markdown
Title: Parse rule for <tool> <version>, <file name>

- Table: <file name>, <level>, written by <tool> <version>
- Conversion: <samples> × <features>; <what was compared, and the result>
- Tried only on made-up rows, or not at all: <…>
- Columns not read: <none, or which and why>
- Existing rule that also accepts this header, if step 1 showed one: <its name, and a column that tells the two tables apart>
- Open questions: <…>
- AI tools used: <…>
```
