# APB2

APB2 (anndata proteomics bridge) is a [rules-driven framework](rule-based.md) for converting
[outputs from proteomics software](supported_software.md#packaged-vendor-table-rules) into AnnData
or MuData. It supports peptidoform-ion, peptidoform, peptide, protein, gene, and peptidoform-fragment quantification levels and
can also store the parsed data in Parquet or DuckDB.

“Rules-driven” means that declarative rule documents describe each vendor table: which columns
contain identifiers, measurements, and metadata, how those columns should be reshaped, and which
constraints the result must satisfy. One shared parser applies those rules, so a new or revised
input format can usually be supported by adding or updating a rule instead of writing a dedicated
reader. The [rules-driven conversion guide](rule-based.md) shows this with equivalent long- and
wide-format examples.

Start with the [MaxQuant quickstart](quickstart.md). Convert six public runs into MuData from the command line, then use Python to inspect the reported quantities and write the protein groups to AnnData.

Try it online:

- [Rules viewer](https://apps-dev.bfabric.org/proteobridge/apb-rules/): every vendor table's parse rules, as apb2 packages them
- [Catalog viewer](https://apps-dev.bfabric.org/proteobridge/apb-catalog/): every catalog set with its entries and coverage
- [APB Studio](https://apps-dev.bfabric.org/proteobridge/apb-studio/): APB's corpus runs over the test vendor files
- [APB Export](https://apps-dev.bfabric.org/apb-export/): convert a vendor table for a downstream tool in the browser

APB2 was discussed and started during the Copenhagen ProteoBench Hackathon, 13–17 April 2026, as
part of the work to improve the backend of the
[ProteoBench platform](https://proteobench.cubimed.rub.de/).

Existing vendor-specific readers for differential expression/abundance analysis provided a second motivation. They are maintained behind
[`prolfquapp::preprocess_software()`](https://prolfqua.github.io/prolfquapp/man/preprocess_software.html)
and in
[`prolfquappPTMreaders`](https://github.com/prolfqua/prolfquappPTMreaders). We plan to move their
[remaining input variants and PTM/site-level formats](supported_software.md#planned-prolfquapp-migrations)
into APB2, so one rules-driven parser can serve both prolfquapp and ProteoBench.

## Choose an interface

| Interface | Start here | Best suited to |
| --- | --- | --- |
| Command line | [Command-line interface](#command-line-interface) or [complete CLI reference](cli.md) | shell use, scripts, and workflow engines |
| Python | [Python API](#python-api) or [complete API reference](api.md) | libraries, notebooks, and custom pipelines |

Both interfaces expose three separate workflows:

```text
vendor table + parameter evidence
    -> convert
    -> h5ad/h5mu, Parquet, or DuckDB

APB2 result
    -> reformat
    -> another result format

APB2 result + sample annotation
    -> annotate
    -> annotated APB2 result
```

## Command-line interface

### Convert

Convert one quantification level to AnnData:

```bash
apb2 convert report.tsv peptidoform_ion --params search-parameters.txt --output results/peptidoform_ion
```

Omit the level to write every compatible level, and select the storage writer directly:

```bash
apb2 convert report.tsv --params search-parameters.txt --format parquet --output results/all-levels
```

The [vendor-conversion guide](conversion.md) covers rule selection, explicit rule documents,
strictness, and output naming.

### Reformat

Change the storage format without parsing the vendor table again:

```bash
apb2 reformat results/all-levels.h5mu results/all-levels.parquet
```

The [result I/O guide](result_io.md) documents the format contracts and fidelity guarantees.

### Annotate

Attach a generic prolfquapp-style sample table to a converted result:

```bash
apb2 annotate results/all-levels.h5mu samples.tsv results/annotated.h5mu
```

The [sample-annotation guide](sample_annotation.md) covers matching, strictness, filtering, and
diagnostics. ProteoBench module annotation and scoring live in the separate `apb-proteobench`
package.

The [complete CLI reference](cli.md) lists every argument, option, and exit status.

## Python API

The Python API exposes storage-neutral values between parsing, transformation, and persistence. File-to-file conversion remains a CLI workflow.

### Parse vendor output in memory

```python
from pathlib import Path

from apb2.api import ParseRuleCompiler

compiler = ParseRuleCompiler.detect(
    Path("report.tsv"),
    Path("search-parameters.txt"),
    requested_levels=("peptidoform_ion",),
    software="spectronaut",
)
parsed_levels = compiler.compile().parse()
```

`compiler.parameters` retains the typed vendor parameters and `compiler.detection` retains the resolved software, version, documents, sources, and levels. Compilation and parsing perform no writes.

### Compile and parse

Use the compiler/parser boundary to keep the parsed result in memory:

```python
from pathlib import Path

from apb2.api import ParseRuleCompiler, write_parsed_levels

parser = ParseRuleCompiler.detect(
    Path("report.tsv"),
    Path("search-parameters.txt"),
    requested_levels=("peptidoform_ion",),
    checks="standard",
).compile()

parsed = parser.parse()
write_parsed_levels(parsed, Path("results/peptidoform_ion.h5ad"))
```

### Read and write results

The suffix selects the format:

```python
from pathlib import Path

from apb2.api import read_parsed_levels, write_parsed_levels

parsed = read_parsed_levels(Path("results.parquet"))
write_parsed_levels(parsed, Path("results.duckdb"))
```

### Annotate a parsed result

`apb2 annotate RESULT SAMPLES TARGET` performs the complete file-to-file operation. The compiler/parser API exposes the storage-neutral transformation:

```python
from pathlib import Path

from apb2.api import AnnotationCompiler, read_parsed_levels, write_parsed_levels

parsed = read_parsed_levels(Path("results/all-levels.h5mu"))
parser = AnnotationCompiler().compile(Path("samples.tsv"))
annotation = parser.parse(parsed)
annotated = annotation.annotate().parsed
write_parsed_levels(annotated, Path("results/annotated.h5mu"))
```

The [complete Python API reference](api.md) documents result values, helper functions, and errors.

## Supported result formats

| Format | Path | Levels | Result behavior |
| --- | --- | --- | --- |
| AnnData | `.h5ad` | exactly one | configured numeric/factor matrix projection |
| MuData | `.h5mu` | one or more | configured matrix projection per modality |
| APB2 Parquet dataset | `.parquet` directory | one or more | exact Polars values and schemas |
| DuckDB | `.duckdb` file | one or more | exact Polars values and schemas; needs `apb2[duckdb]` |

Conversion does not perform sample annotation, FASTA annotation, protein inference, or ProteoBench
scoring. Run those operations explicitly after conversion.

The repository [README](https://github.com/anndata-omics-bridge/apb2#readme) gives the compact
project overview. The [converter architecture](architecture_converter.md) and
[sample-annotation architecture](architecture_annotation.md) record the design and dependency
rules.

## Help and contributions

Witold Wolski maintains APB2. [Ask a usage question or report a bug](https://github.com/anndata-omics-bridge/apb2/issues) on GitHub. [Contributing](https://github.com/anndata-omics-bridge/apb2/blob/main/CONTRIBUTING.md) covers development setup, local tests and pull requests. All participants follow the [code of conduct](https://github.com/anndata-omics-bridge/apb2/blob/main/CODE_OF_CONDUCT.md).
