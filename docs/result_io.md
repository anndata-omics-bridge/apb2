# Read and write parsed results

APB2 result I/O operates on one storage-neutral `ParsedLevels` value. Every format crossing reads
that value and passes it to another writer; there is no DuckDB-to-Parquet or other backend shortcut.

The [APB metadata specification](metadata_specification.md) is the normative contract for namespace ownership, H5AD composition, tool operations and persisted versions. This page describes result-I/O usage and physical fidelity.

Use `pip install 'apb2[duckdb]'` to enable DuckDB result reading and writing. The base install supports HDF5 and Parquet.

## Reformat from the CLI

```bash
apb2 reformat SOURCE TARGET
```

Both formats are inferred from their suffixes:

```bash
apb2 reformat results.h5mu results.parquet
apb2 reformat results.parquet results.duckdb
apb2 reformat results.duckdb results.h5mu
```

The command performs storage conversion only. It does not load rules, read vendor parameter files,
parse vendor tables, annotate FASTA data, or run protein inference.

## Python API

The suffix selects the format:

```python
from pathlib import Path

from apb2.api import read_parsed_levels, write_parsed_levels

parsed = read_parsed_levels(Path("results.duckdb"))
write_parsed_levels(parsed, Path("results.h5mu"))
```

`read_parsed_levels()` returns `ParsedLevels`. `write_parsed_levels()` persists the supplied value, then publishes an adjacent `<artifact>.apb.json` document once the scientific artifact succeeds; `apb2.api.sidecar_path(artifact)` names it. The programmatic equivalent of the CLI command is `write_parsed_levels(read_parsed_levels(source), target)`. The `apb2 convert` and `apb2 annotate` workflows use the same sidecar lifecycle.

## Compact JSON representation

The sidecar is a versioned scientific view with `format: "apb2-result-representation"` and `format_version: "7"`. It is derived from `ParsedLevels`, so h5ad, h5mu, Parquet, and DuckDB results expose the same semantic sections. Projected before a physical artifact exists, its `artifact` member is `null`.

Its JSON Schema is published as [representation.schema.json](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/parse_quant/io/_schema/representation.schema.json), generated from the models in `parse_quant/io/representation_schema.py`. Structural objects allow no unknown keys; `apb` parts and annotation `metadata` stay open, except that producer records follow the summary and details contract. Every sidecar is validated against the schema before it is written, so a document outside it fails the producing call and leaves no sidecar.

It records the artifact basename, physical format and byte size; root and per-level tool metadata; axis schemas, key columns and null counts; structural layer roles, semantic column and layer roles, primary status and shapes; aligned-slot schemas; annotation-table schemas; and feature-relation structure. Every format exposes `root.apb` and each level's `apb`; the two parts are never combined. Persistence and representation reuse the same projection helpers; there is no `shared` field. Optional layer `unit` and `scale` values come from `ParsedLevel.metadata["layer_descriptors"][<layer>]` when a producer records them.

Quantitative layers expose both logical `type` (`number` or `integer`) and physical matrix `dtype`, plus exact columnwise counts, moments, extrema and at most 100 per-observation box summaries. An integer layer may have `dtype: "Float64"` because missing matrix cells use NaN. Whole-layer quartiles use linear interpolation over either all finite values or a deterministic grid sample capped at 100,000 finite cells; nulls and nonfinite cells consume none of that budget. The method, emitted sample count and limit are explicit. NaN, positive infinity and negative infinity are counted separately and excluded. Categorical layers contain only their declared category count and fixed-size known versus missing-or-unknown counts; category codes never receive numerical statistics or box summaries.

The representation never contains matrix cells, complete observation or variable rows, distinct/category values, or generated timestamps. At most 100 observation identities appear once in each level and quantitative summaries refer to them by index. Every bounded collection records total, emitted and truncated status. Producers record the files they read by base name, so stored provenance carries no filesystem path for the representation to rewrite.

Provenance containers that AnnData persistence stores as JSON text (`rule_json` and `plan_json`) are projected back into JSON objects or arrays. Invalid and scalar JSON text remains text, and the scientific artifact's stored `.uns` and extension metadata are not changed. The input-file records and the search-parameter record (below) appear at `root.apb.parse.provenance.input_files` and `root.apb.parse.provenance.search_parameters`; the schema embeds the `Parameters` model's own JSON Schema for the latter.

Sidecar publication invalidates any previous sidecar after the new scientific artifact succeeds, then uses a temporary file plus atomic replacement. If projection or publication fails, the producing call fails, the newly valid scientific artifact remains, and no stale sidecar can describe it.

## Format contracts

### Parquet

An APB2 Parquet result is a directory ending in `.parquet`, not one Parquet file. Its manifest
records levels, ordered logical names, key columns, Polars schemas, aligned and pairwise values,
provenance, and each layer's structural role. The reader deliberately rejects an ordinary vendor Parquet file.

### DuckDB

One `.duckdb` file contains generated physical tables and a versioned APB2 manifest. Logical names
and structural layer roles are metadata and are never interpolated into SQL identifiers.

### h5ad and h5mu

The h5 readers accept APB2-authored objects with tool namespaces directly under `uns["apb"]`: `parse`, `roles`, and extension-owned names such as `fasta` or `proteobench`. The containing object establishes ownership. MuData holds common provenance once; each embedded AnnData holds its rules, roles and results. There are no `shared` or `level` wrappers. Readers are not general importers for arbitrary third-party AnnData or MuData; older layouts are rejected rather than adapted.

`ParsedLevels.uns` and `ParsedLevel.uns` hold the root and level `parse` records. A conversion records every file it read once, in the root record at `provenance.input_files`: `role` (`table`, a preparation's binding role such as `evidence`, or `parameter_file`), `file_name` (the base name, never a path), `size_bytes`, `sha256` of its bytes on disk, `compression` (`gzip` or `none`) and `format`; a table adds `nrows` (its data rows before any filter), `ncols` and `columns` (its full header). A conversion that reads a parameter file also records `provenance.search_parameters.parameters`, the typed record with every field and `null` where the parser recovered nothing. `apb2.api.Parameters.model_validate(record["parameters"])` reads it back. A conversion without a parameter file has no `search_parameters` key. Independent post-parse sections live in each value's `metadata` mapping. Semantic roles are projected to the level part's `roles.columns` and `roles.layers`, as in every backend. Standalone H5AD keeps the root part in `uns["apb"]` and the level part in `uns[<level>]["apb"]`, each with its own `storage` descriptor, so reads restore both owners without merging. The descriptors record physical names, ordering, schemas, keys and matrix locations. Primary data remains exclusively in `X`.

Every format keeps a root `apb` part and per-level `apb` parts apart; h5ad stores the level part at `uns[<level>]["apb"]`. Generic annotation stores its source descriptor once at `<tool>.provenance.annotation` on the root and its matching report and summary at `<tool>.result.annotation` and `<tool>.summary` on each affected level; APB2 has no tool-name branches. See the specification's [version table](metadata_specification.md#versions) for current versions.

An h5ad writer requires exactly one level. An h5mu writer accepts one or more levels. Both compress their arrays with gzip at level 4.

### Semantic rule roles

Rules may assign semantic `roles` directly to var-column and measurement-layer entries. The packaged [role policy](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/schema/role_policy.json) owns both the vocabulary and its permitted declaration owners: `fasta_accessions`, `gene_assignment` and `protein_assignment` belong to `var`, while `abundance` belongs to `layer`.

Conversion assigns these declarations to each level's var columns and layers. `columns` maps each semantic role to one var-column name. `layers` maps each semantic role to the ordered names of all retained layers carrying it; several raw, normalized, MS1, MS2, LFQ, iBAQ, or peak-based layers may therefore share `abundance`. Absent optional layers and pruned columns carry no role.

The compact sidecar exposes the maps under each level's `apb.roles`, and all result backends preserve them without duplicating them in parse provenance. Reformatting does not recalculate or reinterpret the semantic assignments.

Semantic roles do not select AnnData `X`, alter encoding, or participate in occupancy validation. `measurements.primary_layer` chooses `X`; the structural roles below control occupancy.

### Structural layer roles and compatibility

Every backend persists `"measurement"` or `"auxiliary"` with each layer and restores the matching `MeasurementLayerRole` or `AuxiliaryLayerRole`. Structural roles are part of the [current versioned result contract](metadata_specification.md#versions); unsupported previous versions are rejected.

Every layer retained in `ParsedLevel.layers` remains part of the persisted result and is validated, encoded, written, and read. The occupancy comparison runs when a level is parsed, not when it is written, and only measurement layers enter it: auxiliary layers cannot make a sparse measurement look populated, and their own sparsity never makes them effectively empty. The primary layer must have the measurement role.

## Fidelity

Parquet and DuckDB preserve the represented `ParsedLevels` value exactly, including:

- level, frame, column, and layer order;
- each layer's measurement or auxiliary role;
- Polars dtypes;
- null versus NaN;
- string and numeric-looking-string values;
- `obsm`, `varm`, `obsp`, and `varp`;
- root and per-level parse provenance;
- independent root and per-level extension metadata.

h5ad and h5mu intentionally apply the matrix encoding stored with the parsed result. Numeric text
becomes numeric values, configured factor strings become codes, and configured missing sentinels
become missing matrix entries. Reading, representing, rewriting, or reformatting that projected
representation preserves its quantitative-versus-factor semantics and passes stored factor codes
through without encoding them again, but it cannot recover the original layer tokens.

The logical primary layer is physically stored only in `X`; it is not duplicated in `adata.layers`. APB2 restores its logical name when reading the storage descriptor. Direct AnnData consumers therefore use `adata.X` for the primary values and `adata.layers` only for additional layers.

Metadata in `uns["apb"]` stays native mappings, scalars and single-type arrays. A value AnnData cannot store exactly is stored as JSON text instead: for example a list of records, a list mixing types or containing nulls, or a mapping whose key contains `/`. The storage descriptor's `json_values` names each such path, and APB2's readers restore the original values.

See the [Python API](api.md) for signatures and result types.
