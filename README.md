# apb2

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.23151445.svg)](https://doi.org/10.5281/zenodo.23151445)
[![PyPI](https://img.shields.io/pypi/v/apb2.svg)](https://pypi.org/project/apb2/)
[![Quality](https://github.com/anndata-omics-bridge/apb2/actions/workflows/quality.yml/badge.svg)](https://github.com/anndata-omics-bridge/apb2/actions/workflows/quality.yml)
[![Project Status: Active](https://www.repostatus.org/badges/latest/active.svg)](https://www.repostatus.org/#active)

APB2 is a [rules-driven framework](https://anndata-omics-bridge.github.io/apb2/rule-based/) for converting outputs from proteomics
software into AnnData or MuData. It supports peptidoform-ion, peptidoform, peptide, protein, gene, and peptidoform-fragment
quantification levels and can also store the parsed data in Parquet or DuckDB.

“Rules-driven” means that declarative rule documents describe each vendor table: which columns
contain identifiers, measurements, and metadata, how those columns should be reshaped, and which
constraints the result must satisfy. One shared parser applies those rules, so a new or revised
input format can usually be supported by adding or updating a rule instead of writing a dedicated
reader.

Start with the [MaxQuant quickstart](https://anndata-omics-bridge.github.io/apb2/quickstart/) to convert six public runs on the command line and in Python. The [documentation](https://anndata-omics-bridge.github.io/apb2/) includes a [supported-software matrix](https://anndata-omics-bridge.github.io/apb2/supported_software/) listing versions, quantification levels, input tables and parameter parsers.

Try it online:

- [Rules viewer](https://apps-dev.bfabric.org/proteobridge/apb-rules/): every vendor table's parse rules, as apb2 packages them
- [Catalog viewer](https://apps-dev.bfabric.org/proteobridge/apb-catalog/): every catalog set with its entries and coverage
- [APB Studio](https://apps-dev.bfabric.org/proteobridge/apb-studio/): APB's corpus runs over the test vendor files
- [APB Export](https://apps-dev.bfabric.org/apb-export/): convert a vendor table for a downstream tool in the browser

Choose the documentation for your interface:

- [CLI reference](https://anndata-omics-bridge.github.io/apb2/cli/) and [command-line guides](https://anndata-omics-bridge.github.io/apb2/conversion/)
- [Python API reference](https://anndata-omics-bridge.github.io/apb2/api/)

## Installation

APB2 requires Python 3.13 or later.

```bash
pip install apb2
```

The base install reads and writes HDF5 and Parquet results. Add `apb2[duckdb]` for DuckDB results or `apb2[excel]` for MSAngel and ProlineStudio workbooks.

```bash
pip install 'apb2[duckdb,excel]'
```

To install only the `apb2` command, use `uv tool install apb2`.

## Statement of need

Proteomics tools report quantities at different levels, from fragments to protein groups. To compare results across tools, analysts have to reconcile table layouts, identifiers and modification syntax that can change even between versions of the same tool.

APB2 stores each selected level in an AnnData object with samples as observations and features as variables. It represents peptidoforms in ProForma notation and records search settings from supported parameter files. Analysts can inspect the column mappings in the packaged rules. Python preparation hooks join related tables or reshape rows such as chromatographic peaks before the shared parser applies the rules.

APB2 is for developers of analysis and benchmarking software who need many tools' outputs in one form, and for analysts who want to bring results from several tools into the [scverse](https://scverse.org/) ecosystem. It was built for ProteoBench and prolfquapp, which both read the outputs of many tools.

## Related packages

Other Python packages read some of these tables:

- [alphabase](https://github.com/MannLabs/alphabase) `psm_reader`: PSM and precursor tables from AlphaDIA, AlphaPept, DIA-NN, MaxQuant, MSFragger, pFind, Sage and Spectronaut into one pandas table for the AlphaX tools, with a column mapping and a reader class per tool
- [psm_utils](https://github.com/compomics/psm_utils): identification results from many search engines into a list of peptide-spectrum matches; no quantification matrices
- [msmu](https://github.com/bertis-informatics/msmu): Sage, DIA-NN, MaxQuant and FragPipe output into MuData with a reader per tool, followed by its own summarization, normalization and statistics
- [ProteoPy readers](https://proteopy.readthedocs.io/en/stable/api/read.html) for DIA-NN and generic long tables produce AnnData for downstream analysis
- [pyteomics](https://github.com/levitsky/pyteomics): standard formats such as mzML, mzIdentML, pepXML and mzTab, not tool-specific quantification tables

For example, [msmu’s MaxQuant reader](https://github.com/bertis-informatics/msmu/blob/fafd424cfe6f96e45f34524878d6983b5c4d4d82/msmu/_read_write/_reader_registry.py#L143-L161) takes `evidence.txt`, a label and an acquisition mode. In the [six-run quickstart](https://anndata-omics-bridge.github.io/apb2/quickstart/), APB2 reads four MaxQuant tables and `mqpar.xml`. It preserves the reported ion, peptidoform, peptide and protein group quantities alongside the search settings, so analysts can compare MaxQuant’s own protein estimates without recomputing them from ions.

Normalization, aggregation and statistical analysis are separate steps. [apb-export](https://github.com/anndata-omics-bridge/apb-export) writes APB2 results for msmu, ProteoPy, alphapepttools, prolfqua, MSstats, Perseus and QFeatures.

## Motivation and origin

APB2 is a refactoring and performance improvement of the now-discontinued [AnnData Proteomics Bridge (APB v1)](https://github.com/anndata-omics-bridge/anndata-proteomics-bridge).

APB2 is based on the work of [ProteoBench](https://github.com/proteobench/proteobench): it ports ProteoBench's parsing infrastructure — search-parameter parsing, vendor file-format parsing, modification parsing — into one rules-driven converter. See the ProteoBench preprint: [ProteoBench: the community-curated platform for comparing proteomics data analysis workflows](https://www.biorxiv.org/content/10.64898/2025.12.09.692895v2) (bioRxiv, 2025, doi:10.64898/2025.12.09.692895).

Packaged conversion rules include AlphaDIA, AlphaPept, DIA-NN, FragPipe, i2MassChroQ, MaxQuant, MetaMorpheus, MSAngel, PEAKS, ProteoBench Custom, ProlineStudio, quantms, Sage, Spectronaut, and WOMBAT-P; the complete version and input-format matrix is in [supported software](https://anndata-omics-bridge.github.io/apb2/supported_software/).

The work that became APB2 was discussed and started during the Copenhagen ProteoBench Hackathon,
13–17 April 2026, as one of the efforts to improve the backend of the
[ProteoBench platform](https://proteobench.cubimed.rub.de/). The hackathon included the public
[EuBIC-MS Seminar 2026 on 15 April](https://eubic-ms.org/events/latest-developments-and-tools-for-data-analysis/).

APB2 was also motivated by the vendor-specific readers maintained behind
[`prolfquapp::preprocess_software()`](https://prolfqua.github.io/prolfquapp/man/preprocess_software.html)
and in
[`prolfquappPTMreaders`](https://github.com/prolfqua/prolfquappPTMreaders). We plan to move their
remaining input variants and PTM/site-level formats into APB2 so one rules-driven parser can serve
both prolfquapp and ProteoBench, and hopefully other tools analysing quantification data.

## Command-line interface

### Convert

Use a packaged rule selected from the vendor parameter file and source header. `DATA` may be one vendor table or a vendor-result directory:

Text vendor tables may be gzipped, as `report.tsv.gz` or `evidence.txt.gz` inside a result directory; apb2 reads them like the plain file. Parquet, Excel and parameter files are read plain.

`--software` selects the parameter-file grammar and restricts result recognition to that vendor and its declared quantification software. For FragPipe parameters with DIA-NN output, pass `--software fragpipe`. Omit the hint for recognition across parameter-bearing rules; mismatches and ambiguity are errors, not a fallback to unrelated rules.

ProteoBench Custom uploads have no parameter file: `apb2 convert custom.txt peptidoform_ion --software pb_custom --output results/custom`.

```bash
apb2 convert DATA LEVEL --params PARAMETER_FILE [--software VENDOR] [--output BASENAME]
```

Omit `LEVEL` to convert every compatible level into one APB2 result:

```bash
apb2 convert DATA --params PARAMETER_FILE [--software VENDOR] [--format FORMAT] [--output BASENAME]
```

Use an explicit schema-0.11 rule document, with optional search-parameter evidence:

```bash
apb2 convert DATA LEVEL --rule-config RULES_JSON [--params PARAMETER_FILE] \
  [--software VENDOR] [--output BASENAME]
```

`LEVEL` is one of `peptidoform_ion`, `peptidoform`, `peptide`, `protein`, `gene` (DIA-NN), or `peptidoform_fragment`. Repeat `--params` for a tool that writes two parameter files: MetaMorpheus (TOML settings and version text) and quantms (versions YAML and Nextflow params JSON). MaxQuant accepts any nonempty subset of evidence, modification-specific peptide, peptide and protein-group exports. Evidence stays out of the higher-level join and takes its protein group from proteinGroups.txt when present; an omitted level converts every available level. `--format` selects `hdf5`, `parquet`, or `duckdb`. HDF5 uses `.h5ad` with an explicit level and `.h5mu` otherwise. Complete one-to-one observation aliases are aligned; fractionated or unmapped resolutions produce separate outputs such as `result.raw_file.h5mu` and `result.experiment.h5mu`. See [output naming](https://anndata-omics-bridge.github.io/apb2/conversion/#output-naming). `--strict` makes an effectively empty layer a conversion error instead of leaving it out with a finding in the parse record. `--timings-output PATH` optionally writes a separate versioned JSON file containing internal compile, read, parse and write durations plus per-level read/parse durations; it does not enter the APB result or its scientific representation. The command performs conversion only; FASTA annotation and protein inference are not part of it.

### Reformat a parsed result

Change only the persisted format; no vendor parsing or annotation runs:

```bash
apb2 reformat SOURCE TARGET
```

The suffix selects h5ad, h5mu, an APB2 Parquet directory dataset, or DuckDB.

### Annotate samples

Attach a generic prolfquapp-style CSV/TSV table to any APB2 result format:

```bash
apb2 annotate INPUT ANNOTATION OUTPUT
```

The default prolfquapp behavior retains unmatched quantitative observations and writes null
annotation fields. `--unmatched error` requires complete coverage; `--unmatched drop` explicitly
subsets every observation-aligned value. ProteoBench-specific module annotation and scoring live
in the separate `apb-proteobench` package. See the
[sample-annotation guide](https://anndata-omics-bridge.github.io/apb2/sample_annotation/).

## Python API

The compiler/parser APIs expose storage-neutral values for custom pipelines. Result formats also have explicit adapters:

```python
from pathlib import Path

from apb2.api import read_parsed_levels, write_parsed_levels

parsed = read_parsed_levels(Path("result.parquet"))
write_parsed_levels(parsed, Path("result.duckdb"))
```

Parquet and DuckDB preserve Polars result values exactly; h5ad and h5mu apply the stored
numeric/factor matrix projection. Every public result write also publishes an adjacent compact `.apb.json` scientific representation for inspection without loading the full result. See the [Python API reference](https://anndata-omics-bridge.github.io/apb2/api/) for vendor
conversion, annotation, result values, and errors.

## Architecture

Conversion and sample annotation are separate parts of APB2. Their designs and dependency boundaries are documented in
[`docs/architecture_converter.md`](https://anndata-omics-bridge.github.io/apb2/architecture_converter/) and
[`docs/architecture_annotation.md`](https://anndata-omics-bridge.github.io/apb2/architecture_annotation/).

## Development

With Git, [uv](https://docs.astral.sh/uv/) and Make installed, run the following from the directory where you keep your projects.

```bash
git clone https://github.com/anndata-omics-bridge/apb2.git
cd apb2
uv sync --group dev --all-extras
make check
```

Use `uv run apb2 --version` to check the local installation. `make check` includes doctests and a strict documentation build. Before pushing, run `make check-full` to also validate the distributions and test the installed wheel without extras. Use `make docs-serve` to serve the site locally. GitHub Actions publishes the site from `main`.

The rule JSON Schema is a packaged artifact. Developers regenerate it from the Parser V2 rule
package rather than through a user-facing CLI command:

```bash
uv run python -c 'from apb2.parserV2.vendor_parse_rules.schema_artifact import write_artifact; write_artifact()'
```

The result-representation schema, for the `.apb.json` sidecar, is regenerated the same way:

```bash
uv run python -c 'from apb2.parserV2.parse_quant.io.representation_schema import write_representation_schema; write_representation_schema()'
```

## Help and contributions

Witold Wolski maintains APB2. [Ask a usage question or report a bug](https://github.com/anndata-omics-bridge/apb2/issues) on GitHub. [Contributing](https://github.com/anndata-omics-bridge/apb2/blob/main/CONTRIBUTING.md) covers development setup, local tests and pull requests. All participants follow the [code of conduct](https://github.com/anndata-omics-bridge/apb2/blob/main/CODE_OF_CONDUCT.md).

## Citation

If you use APB2, cite the release you used. Every release is archived on Zenodo under [10.5281/zenodo.23151445](https://doi.org/10.5281/zenodo.23151445), and [CITATION.cff](CITATION.cff) holds the citation metadata that GitHub's "Cite this repository" button formats.
