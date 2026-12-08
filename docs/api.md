# Python API

APB2 exposes programmatic boundaries for in-memory vendor parsing, result I/O, and sample annotation. The compiler/parser APIs expose storage-neutral Polars values for composition in larger applications; file-to-file vendor conversion belongs to the CLI command workflow.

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

`packaged_rule_declarations()` maps each packaged `(rule, level)`, with `rule` named as `RuleVariant.rule` names it, to every distinct `rule_json` text that conversion can store for that level, one per declaration some search-parameter evidence selects.

## Schema constants

```python
from apb2.api import FIXED_COLUMNS, VAR_ROLES
```

`FIXED_COLUMNS` names the columns APB2 writes under the same name for every vendor: `ProForma_peptide`, `ProForma_peptidoform`, `ProForma_peptidoform_unlocalized`, `ProForma_ion`, `ProForma_fragment`, `apb_Decoy` and `apb_Contaminant`. Which of them a level carries depends on its rule. `VAR_ROLES` is the set of roles a rule may give a var column (`fasta_accessions`, `gene_assignment`, `protein_assignment`). apb-catalog's `apb_alpha` set catalogs these columns: each of its entries names a fixed column, or the column a rule marks with the role its kind names.

## Convert vendor results

Use the public compiler when another package needs canonical parsed values:

```python
from pathlib import Path

from apb2.api import ParseRuleCompiler, write_parsed_levels

compiler = ParseRuleCompiler.detect(
    Path("report.tsv"),
    Path("search-parameters.txt"),
    requested_levels=("peptidoform_ion",),
    software="spectronaut",
    checks="standard",
)
parser = compiler.compile()
parsed_levels = parser.parse()
write_parsed_levels(parsed_levels, Path("results/peptidoform_ion.h5ad"))
```

Construction binds the physical source, chooses the parameter parser, parses typed parameters, detects compatible rules, and resolves the requested levels. `compile()` returns one `ParserCollection`; `parse()` returns canonical `ParsedLevels` and performs no write. `compiler.parameters` and `compiler.detection` retain the typed parameter and detection results. Storage is selected only by the target passed to `write_parsed_levels()`.

For a ProteoBench Custom upload, use `ParseRuleCompiler.detect(Path("custom.txt"), None, software="pb_custom", requested_levels=("peptidoform_ion",))`. The packaged rule needs no parameter file; `compiler.parameters` is unavailable in this case, while `compiler.detection` still describes the selected rule.

For vendor exports uploaded without search parameters, the Python API provides a separate constructor:

```python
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
compiler = ParseRuleCompiler.from_rule(
    Path("report.tsv"),
    Path("my_rules.json"),
    Path("search-parameters.txt"),
)
parsed_levels, timings = compiler.compile().parse_with_timings()
```

`requested_levels` defaults to every level the rule declares; the optional parameter file adds search-parameter evidence and `compiler.detection.version`. `parse_with_timings()` also returns one `LevelParseTimings` per level, its read and parse seconds.

Levels whose observation identities differ cannot share one file: `parsed_levels.observation_groups()` returns the independently writable results, aligning only one-to-one key mappings. The `apb2 convert` command writes each group to its own file.

See [Convert vendor results](conversion.md) for rule selection, supported levels, validation, and
output naming.

## Search parameters

```python
from apb2.api import Parameters, canonical_modification_names, parse_search_parameters
```

`parse_search_parameters(path, software)` runs the parameter parser registered for `software`, matched case-insensitively, on one parameter file or a tuple of them and returns the typed `Parameters` record that `compiler.parameters` also holds; a file it cannot parse raises `ParamsError`. `canonical_modification_names()` maps each Unimod accession APB2 knows, such as `UNIMOD:4`, to its canonical name, here `Carbamidomethyl`.

## Annotate samples

The annotation API constructs an `Annotation` only after the source has been matched and validated
against one `ParsedLevels`:

```python
from pathlib import Path

from apb2.api import AnnotationCompiler, read_parsed_levels, write_parsed_levels

parsed = read_parsed_levels(Path("input.h5mu"))
parser = AnnotationCompiler(unmatched="error").compile(Path("samples.tsv"))
annotation = parser.parse(parsed)

for level, match in annotation.matches.levels.items():
    print(level, match.coverage, match.corrections)

result = annotation.annotate()
write_parsed_levels(result.parsed, Path("annotated.h5mu"))
```

`AnnotationCompiler.compile()` loads the SDRF or generic delimited source once, detects its format and checks that every SDRF row is label-free. The returned parser is source-bound and can be parsed against several datasets, producing a separate dataset-bound annotation each time. Each `parse()` checks the identifiers again: the prolfquapp key column, null or duplicate identifiers, and names that collide once sanitized.
`parse(parsed)` raises before constructing an annotation when the selected policy is invalid—for
example, when complete coverage was requested but cannot be met. `annotate()` uses the stored
matches and does not recompute them, and returns an `AnnotationResult`: the annotated `parsed` and one coverage report per level.

`AnnotationCompiler(unmatched="keep" | "error" | "drop", include=None)` decides what happens to observations without an annotation row: keep them with null metadata, raise, or drop them; `include` names a Boolean annotation column that further selects observations and requires `"drop"`. A prolfquapp table is keyed by its one column matching `^raw`, `^file`, `^run`, `^channel` or `^Relative`, ignoring case, with optional `<key>_alias` or `<key>_aliases` list values; every other column becomes an obs column. All tables and matching evidence are Polars-backed values. Failures raise `AnnotationError`.

`SdrfSource.read(path)` reads an SDRF for tools that need its columns beyond annotation. `SdrfSource.columns(header)` returns every occurrence of a repeated header in file order, and `data_file_basenames()` supplies the run names vendor tables usually report.

## Read and write results

```python
from pathlib import Path

from apb2.api import read_parsed_levels, sidecar_path, write_parsed_levels

parsed = read_parsed_levels(Path("results.parquet"))
write_parsed_levels(parsed, Path("results.duckdb"))
print(sidecar_path(Path("results.duckdb")))  # results.duckdb.apb.json
```

The suffix selects the format: `.h5ad`, `.h5mu`, `.parquet` or `.duckdb`. `write_parsed_levels()` also publishes an adjacent compact `<artifact>.apb.json` representation, which `sidecar_path(artifact)` names. Converting between formats is `write_parsed_levels(read_parsed_levels(source), target)`; the CLI command `apb2 reformat` does the same. `read_parsed_levels(source, level)` reads one level alone, with every annotation table and the feature relations whose every end it read; a level the result lacks raises `ResultIOError` naming the levels it has. Readers never hold a whole matrix: h5 files are read element by element and each matrix in slabs of feature columns, Parquet and DuckDB layers in batches of rows, and only stored cells are kept. A number layer's NaN read from an h5 file is a missing cell, since h5 stores a missing cell as NaN; `wide()` of such a layer shows null there. An `.h5mu` prefixes each modality's var names with its level (`pfi:`, `prt:`); `write_parsed_levels(parsed, target, var_name_prefix=False)` keeps them as written, the index named after a single String key. `ParsedLevel.export_uns` and `ParsedLevels.export_uns`, empty for parsed results and set through `ParsedLevel.build(..., export_uns=...)` and the `ParsedLevels(..., export_uns=...)` constructor, are written as they are into the file's top-level `uns`, for consumers that read their own keys there.

`UnsJsonCodec` writes and reads one `uns["apb"]` namespace of an h5ad or h5mu file: `encode(metadata, storage)` returns the namespace, storing as JSON text each value AnnData cannot hold exactly; `storage(namespace)` parses its storage descriptor and `decode(namespace, descriptor)` restores the metadata. APB2's h5 writers and readers use it; see [metadata specification](metadata_specification.md).

## Result model

```python
from apb2.api import FinalLayerTable, JsonValue, LevelHierarchy, ParsedLevel, ParsedLevels
```

`ParsedLevels` contains an ordered level mapping whose levels share identical observation key columns, values and order, plus shared JSON-compatible provenance. `hierarchy` holds a self-contained `LevelHierarchy(name, identities)`, imported from `apb2.api`, from fine to coarse; identity names resolve against `level.var.roles` or name var columns directly. Each `ParsedLevel` contains:

- `obs`: the observation axis, with `frame` and `key_columns`
- `var`: the variable axis, with `frame`, `key_columns` and `roles`
- `primary_layer_name: str`
- `layers: dict[str, FinalLayerTable]`
- `obsm: dict[str, polars.DataFrame]`
- `varm: dict[str, polars.DataFrame]`
- `obsp: dict[str, polars.DataFrame]`
- `varp: dict[str, polars.DataFrame]`
- `uns: dict[str, JsonValue]`

### Semantic conversion roles

`FinalLayerTable.semantic_roles` holds semantic roles such as `abundance`; `ParsedLevel.abundance_layers()` returns every abundance layer in authored order, and `abundance_layers(names)` validates the named ones, the primary layer included. Every selection requires the abundance role. `level.var.roles` maps semantic roles such as `protein_assignment` to retained var columns; every role column must be `pl.String`. Readers and writers persist both role maps under `uns["apb"]["roles"]` and reject absent or non-String var role columns.

Consumers discover scientific meaning from these typed maps without knowing vendor-specific names; physical adapters serialize and validate them at the result boundary.

### Structural layer roles

A layer is held as its stored cells, long: `cells` has `var_pos`, `obs_pos` and `value`, one row per stored cell, and a cell no row names holds the layer's fill (null for numbers, the missing code for categories). `height` is the number of var rows and `labels` names one column per obs row. `wide()` builds the matrix, row i for var row i and column j for obs row j, anew on every call; writers widen one block of feature rows of one layer at a time, so no layer is ever wide whole while it is written. Cells returned by parsing are sorted by `var_pos`, then `obs_pos`, and memory-mapped from an unlinked file: an ordinary `pl.DataFrame` whose pages the system can drop and read again. `FinalLayerTable.from_wide()` stores a wide frame. `FinalLayerTable.role` defaults to `MeasurementLayerRole()`. Measurement layers may be primary and enter the occupancy comparison that runs when a level is parsed. `AuxiliaryLayerRole()` is for numeric diagnostics such as counts or component IDs: writers validate, encode, store and restore these layers like any other, but parsing leaves them out of the occupancy comparison, and one cannot be the primary layer.

The structural-role-bearing layer field is:

```python
@dataclass(slots=True)
class FinalLayerTable:
    layer_name: str
    cells: polars.DataFrame          # var_pos UInt32, obs_pos UInt32, value
    height: int                      # var rows
    labels: tuple[str, ...]          # one column label per obs row
    role: FinalLayerRole = field(default_factory=MeasurementLayerRole)
    semantic_roles: tuple[str, ...] = ()
    semantics: FinalLayerSemantics = field(default_factory=QuantitativeLayerSemantics)

    def wide(self) -> polars.DataFrame: ...
    @classmethod
    def from_wide(cls, layer_name, values, *, role=None, semantic_roles=(), semantics=None): ...
```

Pairwise frames have exactly `row`, `column`, and `value` columns. Positions are zero-based local
coordinates into the corresponding final axis.

### Building and querying levels

Every name a consumer needs comes from `apb2.api`. Consumers build levels and attach annotations through methods, never through the axis, role or semantics classes:

```python
from apb2.api import ParsedLevel

level = ParsedLevel.build(
    obs, ("sample",), var, ("peptide",), {"protein_assignment": "protein"},
    primary_layer="Intensity",
    abundance={"Intensity": intensity},
    auxiliary={"Count": counts},
)
level = level.with_layers(abundance={"Summed": summed}, metadata={"history": [...]})
numbers = level.layers["Intensity"].quantitative_values()
```

- `ParsedLevel.build()`: each layer frame has one row per var row and one column per obs row, by position; APB2 names the columns. Abundance layers are measurements with the `abundance` role; auxiliary layers are diagnostics, integer when every column is
- `ParsedLevel.with_layers()`: a new level with layers and `varm` tables added and metadata sections set; existing names raise
- `FinalLayerTable.wide()`: the matrix, one row per var row and one column per obs row, built on each call
- `FinalLayerTable.from_wide()`: a layer stored from such a matrix; every cell that does not hold the fill is stored
- `FinalLayerTable.quantitative_values()`: the numeric value block, wide; a categorical layer raises
- `FinalLayerTable.decoded_values()`: the wide block with category codes replaced by their labels, numbers unchanged
- `ParsedLevels.with_annotation_table()` and `with_feature_relation()`: a new result with a keyed feature table, or a directed relation between features of its levels and annotation tables (`source`, `row`, `target`, `column`, `value`)

## Errors

```python
from apb2.api import ConversionError, ParamsError, ResultIOError
```

Catch `ConversionError` for expected conversion failures from constructing a `ParseRuleCompiler` or from `parse()`: parameter or rule files that do not parse, inputs no rule accepts, values the selected rule rejects, and an effectively empty primary layer (with strict checks, any effectively empty layer). It is a `ValueError`. `compile()` raises none. A parameter, result or rule file that does not exist raises `FileNotFoundError`. Anything else that escapes is a defect.

Catch `ParamsError` from `parse_search_parameters()` for a parameter file that is not in the named software's format, is not UTF-8 text, lacks a field its parser reads or holds text where a number belongs. A malformed JSON file raises `json.JSONDecodeError` and values the `Parameters` schema rejects raise pydantic's `ValidationError`. Through `ParseRuleCompiler` all three arrive as `ConversionError`.

Catch `ResultIOError` for expected result-format failures: an unsupported suffix, or an invalid in-memory or persisted result. Its message names the cause; the subclasses that carry it are APB2-internal.

## Parser/result boundary

Parsing never writes: `parse()` returns `ParsedLevels`, and only `write_parsed_levels()` persists a result.

Parsing and result I/O therefore meet at `ParsedLevel`/`ParsedLevels`; neither computation nor the
result model imitates an AnnData container.

For compiler construction, algorithms and dependency boundaries, see the
[converter architecture](architecture_converter.md); for the rule schema, see
[How rules-driven conversion works](rule-based.md).

## Level hierarchies

Packaged rules name a hierarchy from `hierarchies.json`: `lfq` (peptidoform_fragment, peptidoform_ion, peptidoform, peptide, protein, gene), `psm` (psm, peptidoform_ion, peptidoform, peptide, protein), or `ptm_site` (peptidoform, multisite, site). Level names are open and validated against the declared hierarchy. The collection persists its hierarchy name and complete ordered identities under `uns["apb"]["hierarchy"]`; custom results remain interpretable without the packaged rule configuration. Parser output aligns explicitly declared sample keys to their ordered union, retaining missing cells; readers and writers reject differing observation axes. Parquet uses format version 9 and DuckDB version 8.
