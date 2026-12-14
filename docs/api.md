# Python API

Import the public interface from `apb2.api`. The [MaxQuant quickstart](quickstart.md) supplies the example files for conversion. The [result model](#result-model) examples build a small dataset entirely in memory.

## Discover packaged result rules

`get_rules()` lists packaged quant-result rules by APB2 category, without opening a vendor result or parameter file:

```python
from apb2.api import get_rules

for software in get_rules("DIA", level="peptidoform_ion"):
    print(software.software_name)
    for variant in software.variants:
        print(variant.software_version_pattern, variant.levels)
```

The initial categories are `DDA` and `DIA`; a rule can belong to both. Each variant identifies one packaged rule and retains its own supported quantification levels. `software_version_pattern` is the rule's regular-expression version range, not a list of tested releases. The catalogue reports rule availability, not whether an arbitrary file can be parsed without search parameters. Parameter-parser-only software and ProteoBench-specific UI aliases are not included. Unknown categories raise `ValueError`.

`get_rules()` returns one `SoftwareRules` per result producer, with its `software_name` and a tuple of `RuleVariant` values. `QuantificationLevel` is the type of a level name such as `peptidoform_ion`, as `level` and `RuleVariant.levels` take it; an unknown level also raises `ValueError`.

`RuleVariant.rule` is the document path used in the keys of `packaged_rule_declarations()`. Each `(rule, level)` maps to a tuple of distinct JSON texts that conversion can store as `rule_json`, since some declarations depend on search settings.

```python
import json

from apb2.api import packaged_rule_declarations

declarations = packaged_rule_declarations()
for text in declarations["maxquant_wide/rules.json", "protein"]:
    print(json.loads(text)["software_name"])  # MaxQuant
```

## Schema constants

```python
from apb2.api import FIXED_COLUMNS, VAR_ROLES
```

`FIXED_COLUMNS` names the columns APB2 writes under the same name for every vendor: `ProForma_peptide`, `ProForma_peptidoform`, `ProForma_peptidoform_unlocalized`, `ProForma_ion`, `ProForma_fragment`, `apb_Decoy` and `apb_Contaminant`. Which of them a level carries depends on its rule. `VAR_ROLES` is the set of roles a rule may give a var column (`fasta_accessions`, `gene_assignment`, `protein_assignment`). apb-catalog's `apb_alpha` set catalogs these columns: each of its entries names a fixed column, or the column a rule marks with the role its kind names.

## Convert vendor results

With the [quickstart data](quickstart.md#2-download-an-example-dataset) unpacked, detect the rule, parse one level and write it to AnnData.

```python
from pathlib import Path

from apb2.api import ParseRuleCompiler, write_parsed_levels

folder = Path("maxquant_dda_astral")
compiler = ParseRuleCompiler.detect(
    folder, folder / "mqpar.xml", requested_levels=("protein",), checks="standard"
)
print(compiler.detection.software, compiler.detection.version)
print(compiler.parameters.enzyme)
parser = compiler.compile()
parsed_levels = parser.parse()
write_parsed_levels(parsed_levels, Path("results/groups.h5ad"))
```

- `compiler.detection` records the selected `software`, its `version` when known and ordered `levels`. Each selection identifies the `level`, rule `document`, input `source_path` and table `source`
- `compiler.parameter_file` holds the input `records` and typed `parameters`, or is `None`. Accessing `compiler.parameters` without a parameter file raises `ValueError`
- `compile()` returns a parser bound to the selected sources. Its `parse()` returns `ParsedLevels` in memory

For a ProteoBench Custom quantification upload, use `ParseRuleCompiler.detect(Path("custom.txt"), None, software="pb_custom", requested_levels=("peptidoform_ion",))`. For Custom entrapment, use `software="pb_custom_entrapment"` directly. This upload contains only q-values, so `get_rules()` omits it from the DDA and DIA quantification lists. Neither format needs a parameter file. Use `compiler.detection` for the selected rule. Accessing `compiler.parameters` raises `ValueError`.

For vendor exports uploaded without search parameters, the Python API provides a separate constructor:

```python
from pathlib import Path

from apb2.api import ParseRuleCompiler

compiler = ParseRuleCompiler.from_software(
    Path("combined_ion.tsv"),
    software="fragpipe",
    requested_levels=("peptidoform_ion",),
)
parsed_levels = compiler.compile().parse()
```

`software` is required and names the result producer; for DIA-NN output from a FragPipe workflow, use `software="diann"`. APB2 matches the requested levels against that producer's packaged rules using their source columns and declared version signatures. For DIA-NN 2.x, the declared MS1 columns distinguish DDA from the DIA default without a separate acquisition argument. Ambiguous matches and search settings that columns cannot establish still raise errors. `compiler.detection.version` is `None`, `compiler.parameters` is unavailable, and the normal rule provenance remains in the parsed result. The CLI uses this same constructor for `apb2 convert DATA peptidoform_ion --software DIA-NN` when `--params` is omitted.

A caller-authored schema-0.11 rule file replaces detection:

```python
from pathlib import Path

from apb2.api import ParseRuleCompiler

compiler = ParseRuleCompiler.from_rule(
    Path("report.tsv"),
    Path("my_rules.json"),
    Path("search-parameters.txt"),
)
parsed_levels, timings = compiler.compile().parse_with_timings()
```

`requested_levels` defaults to all levels declared by the rule. A parameter file adds search settings and `compiler.detection.version`. Each `LevelParseTimings` in `timings` records the `level`, input time in `read_seconds` and processing time in `parse_seconds`.

When observation keys differ, `observation_groups()` aligns one-to-one mappings and splits incompatible levels into separately writable results. The CLI does this automatically.

```python
for group in parsed_levels.observation_groups():
    print(tuple(group.levels))
```

See [Convert vendor results](conversion.md) for rule selection, supported levels, validation and output naming.

## Search parameters

`parse_search_parameters(path, software)` reads a path or open file and matches the software name without regard to case. For MetaMorpheus or quantms, pass a tuple of the two input files in either order. This reads the [quickstart](quickstart.md) settings without loading the result tables.

```python
from pathlib import Path

from apb2.api import Parameters, ParamsError, canonical_modification_names, parse_search_parameters

try:
    settings: Parameters = parse_search_parameters(Path("maxquant_dda_astral/mqpar.xml"), "maxquant")
except ParamsError as error:
    print("Invalid MaxQuant settings", error)
else:
    print(settings.enzyme, settings.ident_fdr_protein)  # Trypsin/P 0.05

print(canonical_modification_names()["UNIMOD:4"])  # Carbamidomethyl
```

Missing settings default to `None`, modification lists to `[]` and `acquisition_method` to `"unknown"`.

| `Parameters` fields | Meaning |
| --- | --- |
| `software_name`, `software_version` | Producer and version recorded in the parameter file |
| `search_engine`, `search_engine_version`, `quantification_software`, `quantification_software_version` | Identification and quantification programs and their versions |
| `acquisition_method`, `enable_match_between_runs` | DDA, DIA or unknown, and whether matching across runs was enabled |
| `ident_fdr_psm`, `ident_fdr_peptide`, `ident_fdr_protein` | False discovery thresholds from 0 to 1 at each level |
| `precursor_mass_tolerance`, `fragment_mass_tolerance` | Automatic or absolute `mode`, half-width `value` and `unit` (ppm or Da) for absolute tolerances, optional `label` |
| `enzyme`, `semi_enzymatic`, `allowed_miscleavages` | Protease, whether one terminus may be nonspecific, maximum missed cleavages |
| `min_peptide_length`, `max_peptide_length`, `min_precursor_charge`, `max_precursor_charge` | Search bounds in residues and charge states |
| `min_precursor_mz`, `max_precursor_mz`, `min_fragment_mz`, `max_fragment_mz` | Precursor and fragment mass-to-charge ranges |
| `fixed_mods`, `variable_mods`, `max_mods` | Modification lists and maximum variable modifications per peptide |
| `quantification_method`, `combine_charge_states`, `abundance_normalization_ions` | Quantification method, whether charges were merged and the ion normalization setting |
| `protein_inference`, `predictors_library` | Protein inference setting and source of library predictions |
| `scan_window` | DIA-NN scan radius or Spectronaut ion mobility extraction window |

## Annotate samples

Use a sample table with a run key matching the result observations. The compiler accepts a CSV or TSV path or a Polars frame.

```python
from pathlib import Path

from apb2.api import AnnotationCompiler, read_parsed_levels, write_parsed_levels

parsed = read_parsed_levels(Path("input.h5mu"))
parser = AnnotationCompiler(unmatched="error").compile(Path("samples.tsv"))
annotation = parser.parse(parsed)

for level, match in annotation.matches.levels.items():
    print(level, match.coverage, match.corrections)

result = annotation.annotate()
for level, report in result.reports.items():
    print(level, report.columns_added)
write_parsed_levels(result.parsed, Path("annotated.h5mu"))
```

`AnnotationCompiler.compile()` loads a table once, detects its format and checks that SDRF rows are label-free. Call `parse(parsed)` on the returned parser for each dataset. It validates identifiers and the requested coverage before returning an annotation.

- `annotation.matches.levels` maps each level to aligned rows (`aligned`), a match mask (`matched_rows`), `coverage` counts and any key `corrections`
- `annotate()` reuses these matches. The returned `AnnotationResult` contains the updated `parsed` levels and per-level `reports` of coverage, corrections and `columns_added`

`AnnotationCompiler(unmatched="keep" | "error" | "drop", include=None)` decides what happens to observations without an annotation row: keep them with null metadata, raise, or drop them; `include` names a Boolean annotation column that further selects observations and requires `"drop"`. A prolfquapp table is keyed by its one column matching `^raw`, `^file`, `^run`, `^channel` or `^Relative`, ignoring case, with optional `<key>_alias` or `<key>_aliases` list values; every other column becomes an obs column. All tables and matching evidence are Polars-backed values. Failures raise `AnnotationError`.

### Inspect an SDRF file

`SdrfSource.read()` retains the original headers, including repeats, in `source.headers`. The Polars `source.frame` has unique column names and `source.origin` identifies the file. Use `column()` for a required unique header or `columns()` for all occurrences in file order.

```python
from pathlib import Path

from apb2.api import SdrfSource

sdrf = SdrfSource.read(Path("samples.sdrf.tsv"))
print(sdrf.source.frame.get_column(sdrf.column("comment[data file]")))
print(sdrf.columns("characteristics[organism]"))
print(sdrf.data_file_basenames().to_list())
table = sdrf.table()
print(table.key_columns, table.alias_columns)
```

`table()` prepares the annotation frame for matching. Data file names are the keys and basenames without directories or mass spectrometry extensions are aliases.

## Read and write results

Convert the protein groups from [the conversion example](#convert-vendor-results) to Parquet.

```python
from pathlib import Path

from apb2.api import read_parsed_levels, sidecar_path, write_parsed_levels

parsed = read_parsed_levels(Path("results/groups.h5ad"))
write_parsed_levels(parsed, Path("groups.parquet"))
print(sidecar_path(Path("groups.parquet")))  # groups.parquet.apb.json
```

The suffix selects the format. Use `.h5ad` for one level, `.h5mu` or `.parquet` for one or more levels, or `.duckdb` with `apb2[duckdb]`. `write_parsed_levels()` writes a compact JSON summary next to the result at `sidecar_path(artifact)`.

- `read_parsed_levels(source, level)` reads one level, all annotation tables and relations whose endpoints were loaded. A missing level raises `ResultIOError` listing the available levels
- Readers load HDF5 matrices in blocks of feature columns and Parquet or DuckDB layers in batches of rows. A numeric NaN in HDF5 represents a missing cell and becomes null in `wide()`
- MuData feature names normally carry a level prefix such as `pfi:` or `prt:`. Use `write_parsed_levels(parsed, target, var_name_prefix=False)` to keep the original names

`UnsJsonCodec` preserves JSON values in the `uns["apb"]` namespace of AnnData and MuData. The [storage descriptor](metadata_specification.md) records which values needed JSON text so that decoding restores their original types.

```python
from apb2.api import UnsJsonCodec

codec = UnsJsonCodec()
metadata = {"parse": {"rows": [{"run": "A"}]}}
namespace = codec.encode(metadata, {})
assert codec.decode(namespace, codec.storage(namespace)) == metadata
```

## Result model

`ParsedLevels.levels` maps level names to `ParsedLevel` objects in hierarchy order. A writable group shares the same observation keys, values and order. The optional `hierarchy` defines how to identify features at each level.

- Each level has `obs` (samples) and `var` (features). Each axis has a Polars `frame` and ordered `key_columns`. The `var.roles` mapping links scientific roles such as `protein_assignment` to string columns
- `layers` maps measurement and diagnostic names to `FinalLayerTable` objects. `primary_layer_name` selects the measurement written to `X` in AnnData
- `obsm` and `varm` hold frames aligned with sample and feature rows. `obsp` and `varp` hold pairwise values with zero-based `row` and `column` positions and a `value`
- On both a level and a collection, `uns` holds the parse record, `metadata` holds other producers’ records and `export_uns` supplies top-level keys for AnnData or MuData. `JsonValue` denotes a JSON scalar, list or string-keyed object
- A collection’s `annotation_tables` stores keyed feature tables. Its `feature_relations` stores directed links between rows of levels or annotation tables

### Level hierarchies

A `LevelHierarchy` has a `name` and ordered `identities` from fine to coarse. Each pair names a level and either a column or a semantic role. Use `key()` with the level’s `var` axis to resolve a role to its actual column name.

```python
import polars as pl

from apb2.api import LevelHierarchy, ParsedLevel, ParsedLevels

protein = ParsedLevel.build(
    pl.DataFrame({"run": ["A", "B"]}),
    ("run",),
    pl.DataFrame({"Protein_IDs": ["P1"]}),
    ("Protein_IDs",),
    {"protein_assignment": "Protein_IDs"},
    primary_layer="Intensity",
    abundance={"Intensity": pl.DataFrame({"A": [12.0], "B": [18.0]})},
)
hierarchy = LevelHierarchy(
    "example", (("peptide", "Sequence"), ("protein", "protein_assignment"))
)
assert hierarchy.level_names == ("peptide", "protein")
assert hierarchy.key("protein", protein.var) == "Protein_IDs"
assert LevelHierarchy.from_json(hierarchy.as_json()) == hierarchy

parsed = ParsedLevels({"protein": protein}, uns={}, hierarchy=hierarchy)
```

The persisted `uns["apb"]["hierarchy"]` includes the complete definition, even when only one level was requested. Packaged rules use `lfq`, `psm` or `ptm_site`. `as_json()` returns a JSON-compatible dictionary and `from_json()` validates that dictionary without consulting the packaged rules.

### Measurements and diagnostics

The following examples use `protein` and `parsed` from the previous block. Supply one row per feature and one column per sample, in axis order. `with_layers()` returns a new level, rejects duplicate layer and `varm` names and replaces whole metadata sections by name.

```python
from apb2.api import FinalLayerTable

extended = protein.with_layers(auxiliary={"Count": pl.DataFrame({"A": [3], "B": [4]})})
assert extended.abundance_layers() == ("Intensity",)
layer = extended.layers["Intensity"]
assert layer.quantitative_values().rows() == [(12.0, 18.0)]
assert layer.decoded_values().equals(layer.wide())
copy = FinalLayerTable.from_wide("Copy", layer.wide())
assert copy.wide().equals(layer.wide())
```

- `layer_name` identifies a layer. `height` counts features and `labels` gives one column name per sample. `cells` stores `var_pos`, `obs_pos` and `value` for each stored cell. Missing positions take the numeric null or category missing code
- `wide()` materializes a matrix on demand. `semantics` determines whether values represent numbers or category codes. `decoded_values()` restores category labels and leaves numbers unchanged. `quantitative_values()` rejects categorical layers
- `role` distinguishes measurements from auxiliary diagnostics. Only measurements can be primary and enter the parser’s occupancy checks. Keep the defaults for `from_wide()` when constructing a numeric measurement
- `semantic_roles` describes scientific meaning, such as `abundance`. `abundance_layers()` returns these layer names in declaration order. Pass a list of names to check a selection

### Feature annotations

Attach a table of gene names and link the first protein to the first gene. Both methods return a new collection. `row` indexes the source and `column` indexes the target, starting at zero.

```python
genes = pl.DataFrame({"gene": ["G1"]})
annotated = parsed.with_annotation_table("genes", genes, ("gene",))
links = pl.DataFrame({
    "source": ["protein"], "row": [0], "target": ["genes"], "column": [0], "value": [1.0]
})
linked = annotated.with_feature_relation("protein_gene", links)
assert linked.annotation_tables["genes"].frame.equals(genes)
assert linked.feature_relations["protein_gene"].coordinates.equals(links)
```

## Errors

```python
from apb2.api import AnnotationError, ConversionError, ParamsError, ResultIOError
```

Catch `AnnotationError` for invalid sample tables, ambiguous identifiers or unmet matching requirements.

Catch `ConversionError` for expected conversion failures from constructing a `ParseRuleCompiler` or from `parse()`: parameter or rule files that do not parse, inputs no rule accepts, values the selected rule rejects, and an effectively empty primary layer (with strict checks, any effectively empty layer). It is a `ValueError`. A missing parameter, vendor input or rule file raises `FileNotFoundError`.

Catch `ParamsError` from `parse_search_parameters()` for a parameter file that is not in the named software's format, is not UTF-8 text, lacks a field its parser reads or holds text where a number belongs. A malformed JSON file raises `json.JSONDecodeError` and values the `Parameters` schema rejects raise pydantic's `ValidationError`. Through `ParseRuleCompiler` all three arrive as `ConversionError`.

Catch `ResultIOError` for expected result-format failures: an unsupported suffix, or an invalid in-memory or persisted result. Its message names the cause; the subclasses that carry it are APB2-internal.

For details, see the [converter architecture](architecture_converter.md) and [rule schema](rule-based.md).
