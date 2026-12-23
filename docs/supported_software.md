# Supported software and formats

APB2 selects a packaged conversion rule when its vendor table matches and, for parameter-bearing rules, its software version matches. Both ProteoBench Custom formats use an explicit software name without a parameter file. The tables below describe the rules shipped with APB2. Version labels are concise readings of the match patterns; follow a rule-document link for its exact version expression, required source columns, transformations, and output schema.

## Packaged vendor-table rules

This table has one row per packaged rule document.

| Rule document | Supported versions | Vendor input | Shape | Parameter parser input |
| --- | --- | --- | --- | --- |
| [AlphaDIA 1.10](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/alphadia/v1_10/rules.json) | 1.10.x | `.tsv` | wide | AlphaDIA run log (text) |
| [AlphaDIA 1.12](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/alphadia/v1_12/rules.json) | 1.12.x | `.tsv` | long | AlphaDIA run log (text) |
| [AlphaDIA 2](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/alphadia/v2/rules.json) | 2.x | `.parquet` | long | AlphaDIA run log (text) |
| [AlphaPept](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/alphapept/rules.json) | 0.5.x | `.csv` | long | YAML parameter file |
| [DIA-NN 1.8/1.9](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/diann/v1_8/rules.json) | 1.8.x–1.9.x | `.tsv`, `.txt`, `.parquet` | long | DIA-NN log or captured command/cfg text |
| [DIA-NN 1.7](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/diann/v1_7/rules.json) | 1.0.x–1.7.x | `.tsv` | long | DIA-NN log or captured command/cfg text |
| [DIA-NN 2](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/diann/v2/rules.json) | 2.x | `.parquet` | long | DIA-NN log or captured command/cfg text |
| [FragPipe](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/fragpipe/rules.json) | 22.x to 25.x | `combined_ion.tsv`, `combined_modified_peptide.tsv` | wide | `fragpipe.workflow` |
| [FragPipe FragDIA](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/fragpipe/v25_fragdia/rules.json) | 25.x | `combined_precursor.tsv` | wide | `fragpipe.workflow` |
| [i2MassChroQ](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/i2masschroq/rules.json) | 1.x | `.tsv`, `.txt` | long | i2MassChroQ parameter TSV |
| [MaxQuant](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/maxquant_wide/rules.json) | 1.5.x, 1.6.x, or 2.x | `evidence.txt`, `modificationSpecificPeptides.txt`, `peptides.txt`, `proteinGroups.txt` | long / wide | `mqpar.xml` |
| [MetaMorpheus](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/metamorpheus/rules.json) | 1.x | `AllQuantifiedPeaks.tsv` (`.tsv`) | long | one TOML settings file plus one version-text file |
| [MSAngel](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/msangel/rules.json) | 2.x | `Quantified peptide ions` and, for the protein level, `Protein sets` sheets of an XLSX workbook (`.txt` or `.xlsx`) | wide | MSAngel workflow JSON |
| [PEAKS](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/peaks/rules.json) | 13.x | `.csv` | wide | PEAKS settings text report |
| [ProteoBench Custom](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/pb_custom/rules.json) | version-free | `.txt`, `.tsv` | wide | none; `--software pb_custom` required |
| [ProteoBench Custom entrapment](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/pb_custom_entrapment/rules.json) | version-free | tab-delimited `.csv`, `.tsv`, `.txt` | wide | none; `--software pb_custom_entrapment` required |
| [ProlineStudio](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/prolinestudio/rules.json) | 2.x | `Quantified peptide ions` sheet in an XLSX workbook (`.txt` or `.xlsx`) | wide | parameter sheets in the result workbook |
| [quantms](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/quantms/rules.json) | 1.x | `.csv` | long | quantms versions YAML plus the Nextflow params JSON |
| [Sage](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/sage/rules.json) | 0.x | `.tsv` | wide | Sage JSON parameter file |
| [Spectronaut](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/spectronaut/rules.json) | 19.x or 20.x | `.tsv` | long | Spectronaut settings text report |
| [Spectronaut 21](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/spectronaut/v21/rules.json) | 21.x | `.tsv` | long | Spectronaut settings text report |
| [Spectronaut 15](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/spectronaut/v15/rules.json) | 15.x | `.tsv` | long | Spectronaut settings text report |
| [WOMBAT-P](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/wombat/rules.json) | 0.9.11 | `.csv` | wide | WOMBAT-P YAML parameter file |

`--software` uses lower-case software names; DIA-NN accepts both `diann` and `dia-nn`, WOMBAT-P both `wombatp` and `wombat-p`. The parameter-parser registry applies only to parameter-bearing rules.

MaxQuant uses two table groups: evidence → `peptidoform_ion` (`Raw_file`), with each row's protein group looked up in proteinGroups.txt when present, and joined modification-specific peptide, peptide and protein exports → higher levels (`Experiment`). All nonempty subsets work from a vendor-result directory. A complete one-to-one run/experiment mapping aligns observations; fractionated or unmapped inputs produce separate results. See [conversion and output naming](conversion.md#output-naming).

## Quantification levels by rule

A check mark means that the linked rule document can convert that level. APB2 recognizes nine level names; the packaged rules all use the `lfq` hierarchy and its six levels shown here. The `peptide` level comes only from MaxQuant `peptides.txt`, which is a wide table of per-experiment intensities rather than a per-run ion table. The `gene` level comes only from DIA-NN, which quantifies gene groups, one per `Genes` string; a report without gene names, as from a FASTA without `GN=`, has none.

| Rule document | Peptidoform ion | Peptidoform | Peptide | Protein | Gene | Peptidoform fragment |
| --- | :---: | :---: | :---: | :---: | :---: | :---: |
| [AlphaDIA 1.10](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/alphadia/v1_10/rules.json) | ✓ | — | — | — | — | — |
| [AlphaDIA 1.12](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/alphadia/v1_12/rules.json) | ✓ | — | — | — | — | — |
| [AlphaDIA 2](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/alphadia/v2/rules.json) | ✓ | — | — | ✓ | — | — |
| [AlphaPept](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/alphapept/rules.json) | ✓ | — | — | — | — | — |
| [DIA-NN 1.8/1.9](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/diann/v1_8/rules.json) | ✓ | — | — | ✓ | ✓ | ✓ |
| [DIA-NN 1.7](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/diann/v1_7/rules.json) | ✓ | — | — | ✓ | ✓ | ✓ |
| [DIA-NN 2](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/diann/v2/rules.json) | ✓ | — | — | ✓ | ✓ | — |
| [FragPipe](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/fragpipe/rules.json) | ✓ | ✓ | — | — | — | — |
| [FragPipe FragDIA](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/fragpipe/v25_fragdia/rules.json) | ✓ | — | — | — | — | — |
| [i2MassChroQ](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/i2masschroq/rules.json) | ✓ | — | — | — | — | — |
| [MaxQuant](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/maxquant_wide/rules.json) | ✓ | ✓ | ✓ | ✓ | — | — |
| [MetaMorpheus](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/metamorpheus/rules.json) | ✓ | — | — | — | — | — |
| [MSAngel](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/msangel/rules.json) | ✓ | — | — | ✓ | — | — |
| [PEAKS](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/peaks/rules.json) | ✓ | — | — | — | — | — |
| [ProteoBench Custom](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/pb_custom/rules.json) | ✓ | — | — | — | — | — |
| [ProteoBench Custom entrapment](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/pb_custom_entrapment/rules.json) | ✓ | — | — | — | — | — |
| [ProlineStudio](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/prolinestudio/rules.json) | ✓ | — | — | — | — | — |
| [quantms](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/quantms/rules.json) | ✓ | — | — | — | — | — |
| [Sage](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/sage/rules.json) | ✓ | ✓ | — | — | — | — |
| [Spectronaut](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/spectronaut/rules.json) | ✓ | — | — | ✓ | — | ✓ |
| [Spectronaut 21](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/spectronaut/v21/rules.json) | ✓ | — | — | ✓ | — | ✓ |
| [Spectronaut 15](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/spectronaut/v15/rules.json) | ✓ | — | — | ✓ | — | ✓ |
| [WOMBAT-P](https://github.com/anndata-omics-bridge/apb2/blob/main/src/apb2/parserV2/vendor_parse_rules/documents/wombat/rules.json) | ✓ | ✓ | — | — | — | — |

A WOMBAT-P table holds one of its two levels, and its header decides which: a table with `charge` converts at the peptidoform-ion level, one without at the peptidoform level ([a level's forbidden columns](rule-based.md#a-levels-forbidden-columns)).

A FragPipe table's header decides its rule and level. `combined_ion.tsv` and `combined_modified_peptide.tsv` are IonQuant's: the first has `Charge` and converts at the peptidoform-ion level, the second has `Charges` and converts at the peptidoform level. `combined_precursor.tsv` is written by FragDIA, which FragPipe runs since version 25, and has `Global Precursor Q Value`, which the IonQuant ion table lacks. A FragPipe workflow that quantifies with DIA-NN yields a DIA-NN report, which the DIA-NN rules convert; pass `--software fragpipe` with the workflow.

## Planned prolfquapp migrations

Another motivation for APB2 is to replace hand-written, application-local readers with reusable,
rules-driven conversion. Today, the
[`prolfquapp::preprocess_software()` dispatcher](https://github.com/prolfqua/prolfquapp/blob/master/R/preprocess_software.R#L137)
and its
[software-function registry](https://github.com/prolfqua/prolfquapp/blob/master/R/preprocess_software.R#L9)
preprocess DIA-NN, MaxQuant peptide, FragPipe TMT/PSM and DIA/MSstats, and Spectronaut BGS outputs.
The separate
[`prolfquappPTMreaders` registry](https://github.com/prolfqua/prolfquappPTMreaders/blob/main/R/prolfqua_preprocess_functions.R)
adds FragPipe single-site, multi-site, and combined-site STY inputs plus Spectronaut site reports.

These existing pipeline inputs define the next migration targets:

| Source | Software or pipeline | Output and related files | Existing reader mode | Upstream preprocessor | Current APB2 coverage |
| --- | --- | --- | --- | --- | --- |
| prolfquapp | DIA-NN | `report.tsv`, `diann-output.tsv`, or `report.parquet`; FASTA | protein or peptide | [`preprocess_DIANN()`](https://github.com/prolfqua/prolfquapp/blob/master/R/preprocess_DIANN.R#L210) | DIA-NN 1.x and 2.x tables are packaged; peptide-mode parity remains |
| prolfquapp | FragPipe TMT | `psm.tsv`; FASTA | protein or peptide | [`preprocess_FP_PSM()`](https://github.com/prolfqua/prolfquapp/blob/master/R/preprocess_FP_PSM.R#L511) | a different FragPipe TSV rule exists; PSM/TMT parity is not yet claimed |
| prolfquapp | MaxQuant | `peptides.txt`; FASTA | protein or peptide | [`preprocess_MQ_peptide()`](https://github.com/prolfqua/prolfquapp/blob/master/R/preprocess_MaxQuant.R#L369) | both `evidence.txt` and `peptides.txt` are packaged |
| prolfquapp | MSstats | `msstats*.csv` or `msstats*.tsv`; FASTA | protein or peptide | [`preprocess_MSstats()`](https://github.com/prolfqua/prolfquapp/blob/master/R/preprocess_MSstats.R#L210) | no packaged rule |
| prolfquapp | FragPipe DIA via MSstats | `msstats*.csv` or `msstats*.tsv`; FASTA | protein or peptide | [`preprocess_MSstats_FPDIA()`](https://github.com/prolfqua/prolfquapp/blob/master/R/preprocess_MSstats.R#L87) | no packaged rule |
| prolfquapp | Spectronaut BGS | `*BGS Factory Report (Normal).tsv` or `*_Report.tsv`; FASTA | protein or peptide | [`preprocess_BGS()`](https://github.com/prolfqua/prolfquapp/blob/master/R/preprocess_BGS_default.R#L115) | Spectronaut TSV is packaged; BGS and peptide-mode parity remain to be verified |
| prolfquappPTMreaders | FragPipe single-site | `abundance_single-site_None.tsv`; FASTA | single PTM site | [`preprocess_FP_multi_site()`](https://github.com/prolfqua/prolfquappPTMreaders/blob/main/R/preprocess_FP_multisite.R#L147) | no packaged site-level rule |
| prolfquappPTMreaders | FragPipe multi-site | `abundance_multi-site_None.tsv`; FASTA | multiple PTM sites | [`preprocess_FP_multi_site()`](https://github.com/prolfqua/prolfquappPTMreaders/blob/main/R/preprocess_FP_multisite.R#L147) | no packaged site-level rule |
| prolfquappPTMreaders | FragPipe combined STY | `combined_site_STY_*.tsv`; `.fp-manifest`; FASTA | PTM site | [`preprocess_FP_combined_STY()`](https://github.com/prolfqua/prolfquappPTMreaders/blob/main/R/preprocess_FP_combined_STY.R#L152) | no packaged site-level rule |
| prolfquappPTMreaders | Spectronaut PTM | `Report*.tsv`, typically `*Report_WithProteinRollup.tsv`; optional FASTA | single phosphosite | [`preprocess_BGS_site()`](https://github.com/prolfqua/prolfquappPTMreaders/blob/main/R/preprocess_BGS_site.R#L134) | no packaged site-level rule |

We plan to move the remaining input variants and PTM/site-level formats from those R readers into
APB2. The goal is one parser and rule-document API that can serve both prolfquapp and ProteoBench.
This table is a roadmap, not a claim of current support. The packaged-rule tables above remain the
authoritative inventory of what APB2 can convert today. Test-only, simulated, and metabolomics
readers from the prolfquapp registry are outside this proteomics migration list.

## Persisted APB2 results

After conversion, the same storage-neutral `ParsedLevels` value can be written in any supported
result format:

| Format | Path | Levels | Result behavior |
| --- | --- | --- | --- |
| AnnData | `.h5ad` | exactly one | configured numeric/factor matrix projection |
| MuData | `.h5mu` | one or more | configured matrix projection per modality |
| APB2 Parquet dataset | `.parquet` directory | one or more | exact Polars values and schemas |
| DuckDB | `.duckdb` file | one or more | exact Polars values and schemas |
