# Convert vendor results

`apb2 convert` reads one supported vendor table or a directory of vendor-result tables, selects or loads its rules, parses one or more quantification levels, and writes the selected APB2 storage format.

Use `pip install 'apb2[excel]'` for MSAngel and ProlineStudio workbooks, including workbooks saved with a `.txt` suffix, and `pip install 'apb2[duckdb]'` for `--format duckdb`.

## Packaged rules

The normal route uses the vendor parameter file and source header to select a packaged rule:

```bash
apb2 convert DATA LEVEL --params PARAMETER_FILE [--software VENDOR] [--output BASENAME]
```

For example:

```bash
apb2 convert report.tsv peptidoform_ion \
    --params search-parameters.txt \
    --software spectronaut \
    --output results/peptidoform_ion
```

APB2 appends `.h5ad` to the output basename. `LEVEL` is one of:

- `peptidoform_ion`
- `peptidoform`
- `peptide`
- `protein`
- `gene` (DIA-NN)
- `peptidoform_fragment`

Repeat `--params` for a tool that writes two parameter files: MetaMorpheus (TOML settings and version text) and quantms (versions YAML and Nextflow params JSON).

The [support matrix](supported_software.md#quantification-levels-by-rule) shows which packaged rule documents currently produce each level.

`--software` names the parameter-file grammar and limits result recognition to that vendor plus any quantification software declared in its parameters. For example, `--software fragpipe` reads FragPipe parameters and can select DIA-NN rules for a DIA-NN quantitative export. Parameter software and result software remain distinct in provenance. A mismatch is an error; APB2 does not fall back to unrelated vendors.

Without `--software`, APB2 recognizes the input across parameter-bearing packaged vendors, then parses parameters using the recognized vendor and resolves its rules. Ambiguity is reported explicitly. If a compound workflow uses a different parameter grammar, supply `--software`. Version, header and requested-level checks still apply; an actual workbook named `.txt` remains supported.

For a result without search parameters, pass its result-producer name to select a packaged rule from the file columns:

```bash
apb2 convert report.parquet peptidoform_ion --software DIA-NN --output results/peptidoform_ion
```

APB2 reads the file format from the source extension; no separate DIA/DDA or Parquet/text switch is needed. DIA-NN 2.x uses declared MS1 columns to select its DDA primary layer, with the DIA layer as its declared default. If the file does not identify one rule or a required search setting cannot be inferred, conversion fails explicitly. A compound workflow must name the result producer, for example `DIA-NN` rather than `FragPipe` when DIA-NN produced the quantification table.

Choose the ProteoBench Custom rule by module. Both accept tab-delimited files without search parameters.

```bash
apb2 convert CustomFormat_DDA_quant_ions_test.txt peptidoform_ion --software pb_custom --output results/custom
apb2 convert custom_format_entrapment.csv peptidoform_ion --software pb_custom_entrapment --output results/entrapment
```

Quantification (`pb_custom`) reads `Sequence`, `Proteins`, `Charge`, `Modified sequence` and one intensity column per run.

[Entrapment](https://github.com/Proteobench/ProteoBench/blob/11006c27870872989a8216b0d3ce82471a02be17/docs/modules/dia/entrapment-dia-astral.md#L201-L214) (`pb_custom_entrapment`) reads `Peptide` (stripped), `Sequence` (ProForma), `Charge` and `Q-Value`. The single observation covers the entire submission. Its primary layer `Q_Value` holds the lowest reported q-value per precursor, including zero. This table has no abundance layer.

Search settings that are not established by the file remain unavailable; for example, Sage's charge-combination setting still requires a parameter file.

## Convert every compatible level

Omit `LEVEL` to compile and parse every compatible level:

```bash
apb2 convert report.tsv \
    --params search-parameters.txt \
    --format parquet \
    --output results/all-levels
```

This route appends `.parquet`. Each level is parsed independently into one storage-neutral `ParsedLevels` value, then APB2's public writer persists that value. The default `--format hdf5` appends `.h5mu`; `--format duckdb` appends `.duckdb`.

## Vendor-result directories

Pass a directory when one vendor reports different quantification levels in separate tables:

```bash
apb2 convert maxquant-results --params mqpar.xml --output results/maxquant
apb2 convert maxquant-results peptide --params mqpar.xml --output results/peptides
```

MaxQuant accepts any nonempty subset of its four exports. Evidence becomes ions keyed by `Raw_file`, retaining `Experiment` and `Fraction` as metadata. When proteinGroups.txt is present, the evidence preparation gives each row its protein group, the referenced group that holds the leading razor protein, as `Protein_IDs`, the name and values of the protein level's key; with evidence alone, `Protein_IDs` is evidence's own `Proteins`. The other exports are joined through their shared evidence-ID references, kept wide, and decomposed into peptidoform, peptide and protein levels with `Experiment` observations. With proteinGroups.txt, each peptide's `Protein_IDs` is the group it joins, the one holding its leading razor protein; with peptides.txt alone, it is `Leading_razor_protein`. No evidence rows enter that join. Omitting `LEVEL` produces only supplied levels; explicitly requesting an unavailable level fails before writing.

AlphaDIA matrix and precursor metadata are one directory input:

```bash
apb2 convert alphadia-results peptidoform_ion \
    --params parameters.txt --software alphadia --output results/peptidoform_ion
```

AlphaDIA 1.12 joins matrix values with precursor metadata; it never substitutes secondary intensities. Ambiguous roles, missing required inputs and conflicting identities fail before writing. Preparation runs once per selected table group and records its duration and estimated frame size in that group's `input_preparation` provenance; each file it read, with its rows and header, appears in the root `input_files`. Direct evidence has no preparation provenance.

## Explicit rule document

Use a schema-0.11 rule document directly when rule selection is owned by the caller:

```bash
apb2 convert report.tsv peptidoform_ion \
    --rule-config rules.json \
    --output results/peptidoform_ion
```

Parameter evidence remains optional on this route:

```bash
apb2 convert report.tsv peptidoform_ion \
    --rule-config rules.json \
    --params search-parameters.txt \
    --software spectronaut \
    --output results/peptidoform_ion
```

`--software` selects the parameter-file grammar independently of an explicit rule document. When omitted, the document's software selects that grammar. Explicit documents bypass packaged rule recognition.

Explicit rules support the same directory bundles as packaged detection. Each table group independently selects direct input or preparation before source-column validation. See [rule authoring](rule-based.md#one-software-multiple-input-tables) for the `tables` structure.

## Uninformative columns and layers

A column or layer that carries no information is not created; each level's `parse` record lists it under `result.uninformative_fields` and counts it in the summary entries `single_valued_fields` and `effectively_empty_fields`:

- Single-valued: every cell holds one value, judged from two cells on; the finding keeps the value. A field that also has empty cells is kept, since which cells are empty is information. An Astral run's ion-mobility layers, all 0, are one case
- Empty: no filled cell; the finding keeps the filled count, 0
- Effectively empty: a measurement layer under 0.1% filled while another is at least half filled; the finding adds the occupancy and a six-number summary of its values
- Kept whatever they hold: axis keys, columns a role names, computed columns, the inputs of `apb_Decoy` and `apb_Contaminant`, the primary and sample layers. An empty primary layer is an error

Add `--strict` to make an effectively empty layer a conversion error instead:

```bash
apb2 convert report.tsv peptidoform_ion --params parameters.txt --strict
```

Strictness changes validation policy only. It does not select a different parser.

## Output naming

`--output` is a basename. Do not include the suffix that APB2 appends:

```text
--format hdf5, explicit LEVEL  -> BASENAME.h5ad
--format hdf5, omitted LEVEL   -> BASENAME.h5mu
--format parquet               -> BASENAME.parquet
--format duckdb                -> BASENAME.duckdb
```

Without `--output`, APB2 replaces the source suffix with the selected suffix.

Different observation identities are combined only through an explicit, complete one-to-one metadata mapping. For MaxQuant, higher-level experiment labels are then aligned to raw-file keys, retaining `Experiment` metadata without changing measurement values or order. Otherwise APB2 writes separate results: for example, `maxquant.raw_file.h5mu` and `maxquant.experiment.h5mu` for fractionated or unmapped inputs. It never aggregates ions to experiments or duplicates experiment quantities across fractions. Each split output retains the requested format and receives its own JSON sidecar; no unsuffixed combined result is written. An existing combined target is refused before writing split outputs.

The CLI logs every actual output. Observed mappings and alignment decisions are serialized as JSON in `observation_relationships` parse provenance.

See the [CLI reference](cli.md) for the complete command surface, the
[Python API](api.md#convert-vendor-results) for programmatic conversion, and
[result I/O](result_io.md) for changing a persisted format afterwards.
