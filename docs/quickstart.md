# Quickstart

This tutorial converts a public MaxQuant result into MuData and AnnData, first with the `apb2` command and then with the Python API. The examples use apb2 0.1.5, Python 3.13 or later, `curl` and `unzip`. Allow about 150 MB for the download, extracted data and results in addition to the Python environment.

## 1. Install apb2

Install the development version from GitHub in a Python 3.13 or later virtual environment. This includes the command-line tool and the Python package with AnnData and MuData. The current PyPI release, 0.1.4, requires you to create the output directory yourself.

```bash
pip install "apb2 @ https://github.com/anndata-omics-bridge/apb2/archive/refs/heads/main.zip"
apb2 --version
```

```text
0.1.5
```

## 2. Download an example dataset

You get a complete MaxQuant 2.0.1.0 label-free search of the ProteoBench DDA benchmark samples measured on an Orbitrap Astral: human, yeast and E. coli digests mixed at two ratios (conditions A and B), three runs each. It is one dataset of the Zenodo record [APB quantitative proteomics example datasets](https://doi.org/10.5281/zenodo.24418695), licensed Apache-2.0.

```bash
curl -L -o maxquant_dda_astral.zip "https://zenodo.org/records/24418695/files/maxquant_dda_astral.zip?download=1"
unzip maxquant_dda_astral.zip
```

```text
Archive:  maxquant_dda_astral.zip
  inflating: maxquant_dda_astral/evidence.txt
  inflating: maxquant_dda_astral/modificationSpecificPeptides.txt
  inflating: maxquant_dda_astral/mqpar.xml
  inflating: maxquant_dda_astral/p34486_Proteobench_TripleProteome_20240614.fasta
  inflating: maxquant_dda_astral/parameters.txt
  inflating: maxquant_dda_astral/peptides.txt
  inflating: maxquant_dda_astral/proteinGroups.txt
  inflating: maxquant_dda_astral/provenance.json
  inflating: maxquant_dda_astral/summary.txt
```

apb2 reads the four MaxQuant tables `evidence.txt`, `modificationSpecificPeptides.txt`, `peptides.txt` and `proteinGroups.txt`, and the search parameters in `mqpar.xml`. It does not read the FASTA file or the other files.

## 3. Convert on the command line

You get one MuData file holding every quantification level the tables support, and a JSON summary next to it.

```bash
apb2 convert maxquant_dda_astral --params maxquant_dda_astral/mqpar.xml --output results/maxquant_astral
```

- `maxquant_dda_astral`: the MaxQuant result folder; apb2 reads the tables in it together
- `--params`: the search-parameter file; with the table headers, it selects apb2's packaged MaxQuant rule
- no level argument: apb2 converts every level the tables support and writes `.h5mu`
- `--output`: a basename; apb2 appends the suffix and creates the folder if needed

apb2 logs each step to stderr. The log ends with the detected software and one line per level, giving its shape (observations × features) and its layers. Timestamps and logger names are removed here:

```text
vendor=maxquant software_version=1.6.2.3
level=peptidoform_ion shape=(6, 17987) layers=['Intensity', 'MS_MS_count', 'Retention_time', 'Retention_length', 'Calibrated_retention_time', 'Calibrated_retention_time_start', 'Calibrated_retention_time_finish', 'Score', 'PEP', 'Type']
level=peptidoform shape=(6, 17018) layers=['Intensity', 'Identification_type']
level=peptide shape=(6, 16701) layers=['Intensity', 'LFQ_intensity', 'Identification_type']
level=protein shape=(6, 3976) layers=['Intensity', 'LFQ_intensity', 'iBAQ', 'Identification_type']
wrote results/maxquant_astral.h5mu
```

Each MaxQuant table gives one level: `evidence.txt` the `peptidoform_ion` level, `modificationSpecificPeptides.txt` the `peptidoform` level, `peptides.txt` the `peptide` level and `proteinGroups.txt` the `protein` level. The version 1.6.2.3 is the one this `mqpar.xml` records; the search ran MaxQuant 2.0.1.0, as `parameters.txt` reports.

```bash
ls results
```

```text
maxquant_astral.h5mu
maxquant_astral.h5mu.apb.json
```

`maxquant_astral.h5mu` is the MuData result. `maxquant_astral.h5mu.apb.json` describes it in compact JSON: its levels, columns and layers with summary statistics, the parsed search parameters, and the size and SHA-256 of every input file. You can read it without loading the result, for example to see how many cells of each level's primary layer hold a value:

```python
import json

with open("results/maxquant_astral.h5mu.apb.json") as handle:
    summary = json.load(handle)

for level in summary["levels"]:
    primary = next(layer for layer in level["layers"] if layer["primary"])
    statistics = primary["statistics"]
    print(level["name"], primary["name"], statistics["finite_count"], "of", statistics["total_count"])
```

```text
peptidoform_ion Intensity 89789 of 107922
peptidoform Intensity 85256 of 102108
peptide Intensity 82143 of 100206
protein Intensity 17586 of 23856
```

## 4. Open the result in Python

You get one AnnData object per level inside one MuData object. Runs are the observations (`obs`), features are the variables (`var`), the primary quantity, here MaxQuant's `Intensity`, is `X`, and the other per-run values are `layers`.

```python
import mudata

mdata = mudata.read_h5mu("results/maxquant_astral.h5mu")
print(mdata)
```

```text
MuData object with n_obs × n_vars = 6 × 55682
  uns:	'apb'
  4 modalities
    peptidoform_ion:	6 × 17987
      obs:	'Raw_file', 'Experiment'
      var:	'Sequence', 'Modified_sequence', 'Modifications', 'Charge', 'Mass', 'Proteins', 'Leading_proteins', 'Leading_razor_protein', 'protein_Protein_IDs', 'Protein_IDs', 'ProForma_peptidoform', 'ProForma_peptide', 'ProForma_ion', 'Reverse', 'Potential_contaminant', 'apb_Decoy', 'apb_Contaminant'
      uns:	'apb'
      layers:	'Calibrated_retention_time', 'Calibrated_retention_time_finish', 'Calibrated_retention_time_start', 'MS_MS_count', 'PEP', 'Retention_length', 'Retention_time', 'Score', 'Type', None
    peptidoform:	6 × 17018
      obs:	'Raw_file', 'Experiment'
      var:	'Score', 'Reverse', 'Potential_contaminant', 'Sequence', 'Modifications', 'Proteins', 'Protein_Groups', 'Mass', 'Missed_cleavages', 'Charges', 'PEP', 'Delta_score', 'Retention_time', 'Calibrated_retention_time', 'Unique_Groups', 'Unique_Proteins', 'apb_Decoy', 'apb_Contaminant', 'ProForma_peptidoform_unlocalized', 'ProForma_peptide'
      uns:	'apb'
      layers:	'Identification_type', None
    peptide:	6 × 16701
      obs:	'Raw_file', 'Experiment'
      var:	'Score', 'Reverse', 'Potential_contaminant', 'Sequence', 'Proteins', 'Leading_razor_protein', 'protein_Protein_IDs', 'Length', 'Missed_cleavages', 'Mass', 'Charges', 'PEP', 'Start_position', 'End_position', 'Unique_Groups', 'Unique_Proteins', 'apb_Decoy', 'apb_Contaminant', 'Protein_IDs', 'ProForma_peptide'
      uns:	'apb'
      layers:	'Identification_type', 'LFQ_intensity', None
    protein:	6 × 3976
      obs:	'Raw_file', 'Experiment'
      var:	'Score', 'Reverse', 'Potential_contaminant', 'Protein_IDs', 'Majority_protein_IDs', 'Fasta_headers', 'Number_of_proteins', 'Peptides', 'Razor_unique_peptides', 'Unique_peptides', 'Sequence_coverage_percent', 'Mol_weight_kDa', 'Q_value', 'Only_identified_by_site', 'apb_Decoy', 'apb_Contaminant'
      uns:	'apb'
      layers:	'Identification_type', 'LFQ_intensity', 'iBAQ', None
```

The `var` columns are the vendor's columns under the names the packaged rule gives them, such as `Leading_razor_protein` for `Leading razor protein`. apb2 adds the same columns for every vendor: peptides and ions in ProForma notation (`ProForma_peptide`, `ProForma_peptidoform`, `ProForma_ion`) and the flags `apb_Decoy` and `apb_Contaminant`. anndata lists `X` among the layers as `None`.

Each level is an ordinary AnnData object. The protein level has the six runs and 3976 protein groups:

```python
protein = mdata["protein"]
print("\n".join(protein.obs_names))
print(protein.var[["Protein_IDs", "Peptides", "Q_value", "apb_Contaminant"]].head(3).to_string())
print(protein.X[:3, :3])
print(protein.layers["LFQ_intensity"][:3, :3])
```

```text
LFQ_Astral_DDA_15min_50ng_Condition_B_REP3
LFQ_Astral_DDA_15min_50ng_Condition_A_REP2
LFQ_Astral_DDA_15min_50ng_Condition_B_REP2
LFQ_Astral_DDA_15min_50ng_Condition_B_REP1
LFQ_Astral_DDA_15min_50ng_Condition_A_REP3
LFQ_Astral_DDA_15min_50ng_Condition_A_REP1
                                                                             Protein_IDs  Peptides  Q_value  apb_Contaminant
prt:sp|Q86U42|PABP2_HUMAN                                          sp|Q86U42|PABP2_HUMAN         5      0.0            False
prt:sp|P28482|MK01_HUMAN;sp|P27361|MK03_HUMAN  sp|P28482|MK01_HUMAN;sp|P27361|MK03_HUMAN         8      0.0            False
prt:sp|Q9Y2Z0|SGT1_HUMAN                                            sp|Q9Y2Z0|SGT1_HUMAN         9      0.0            False
[[72355000. 80684000. 47025000.]
 [67352000. 79332000. 55111000.]
 [52191000. 94124000. 49044000.]]
[[23955000. 18451000.  8668200.]
 [21430000. 18578000.  8067200.]
 [26582000. 20545000.  7949400.]]
```

Variable names carry the level prefix `prt:`, so features stay unique across levels. `X[:3, :3]` holds `Intensity` for the first three runs and protein groups, and `layers["LFQ_intensity"]` MaxQuant's LFQ intensities for the same cells.

## 5. Convert with the Python API

You get the parsed result in memory as Polars tables, which you can inspect before writing it to any result format. This example converts the protein level only:

```python
from pathlib import Path

from apb2.api import ParseRuleCompiler, write_parsed_levels

compiler = ParseRuleCompiler.detect(
    Path("maxquant_dda_astral"),
    Path("maxquant_dda_astral/mqpar.xml"),
    requested_levels=("protein",),
    software="maxquant",
)
print(compiler.detection.software, compiler.detection.version)
print(compiler.parameters.enzyme, compiler.parameters.ident_fdr_protein)

parsed = compiler.compile().parse()
protein = parsed.levels["protein"]
print(protein.primary_layer_name, list(protein.layers))
print(protein.var.frame.select("Protein_IDs", "Peptides", "Q_value").head(3))

write_parsed_levels(parsed, Path("results/protein.h5ad"))
```

```text
maxquant 1.6.2.3
Trypsin/P 0.05
Intensity ['Intensity', 'LFQ_intensity', 'iBAQ', 'Identification_type']
shape: (3, 3)
┌─────────────────────────────────┬──────────┬─────────┐
│ Protein_IDs                     ┆ Peptides ┆ Q_value │
│ ---                             ┆ ---      ┆ ---     │
│ str                             ┆ i64      ┆ f64     │
╞═════════════════════════════════╪══════════╪═════════╡
│ sp|Q86U42|PABP2_HUMAN           ┆ 5        ┆ 0.0     │
│ sp|P28482|MK01_HUMAN;sp|P27361… ┆ 8        ┆ 0.0     │
│ sp|Q9Y2Z0|SGT1_HUMAN            ┆ 9        ┆ 0.0     │
└─────────────────────────────────┴──────────┴─────────┘
```

- `ParseRuleCompiler.detect()` reads the parameter file and the table headers and selects the packaged rule for each requested level; `compiler.detection` and `compiler.parameters` keep what it found
- `compile()` returns a parser, and `parse()` returns the parsed levels without writing anything
- `write_parsed_levels()` takes the format from the suffix: `.h5ad` for one level, `.h5mu`, `.parquet`, or `.duckdb` with `pip install 'apb2[duckdb]'`

The written file opens with anndata:

```python
import anndata

adata = anndata.read_h5ad("results/protein.h5ad")
print(adata)
```

```text
AnnData object with n_obs × n_vars = 6 × 3976
    obs: 'Experiment'
    var: 'Score', 'Reverse', 'Potential_contaminant', 'Protein_IDs', 'Majority_protein_IDs', 'Fasta_headers', 'Number_of_proteins', 'Peptides', 'Razor_unique_peptides', 'Unique_peptides', 'Sequence_coverage_percent', 'Mol_weight_kDa', 'Q_value', 'Only_identified_by_site', 'apb_Decoy', 'apb_Contaminant'
    uns: 'apb', 'protein'
    layers: 'Identification_type', 'LFQ_intensity', 'iBAQ', None (.X)
```

Converted alone, the protein level's observations are MaxQuant experiments (`Experiment`). In the four-level result of step 3, apb2 matched them to the raw files of `evidence.txt`, because each experiment here holds one raw file. `write_parsed_levels()` also wrote the JSON summary `results/protein.h5ad.apb.json`.

## Next steps

- [Convert vendor results](conversion.md): rule selection, single levels, explicit rule documents, output naming
- [Python API](api.md): the compiler, result values, reading and writing results, sample annotation
- [Supported software and formats](supported_software.md): every packaged vendor rule, its versions, inputs and levels
- [Annotate samples](sample_annotation.md): attach a sample table to a converted result
