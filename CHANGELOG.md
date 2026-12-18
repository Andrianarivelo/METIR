# METIR 0.2.0 development preview

The new study pipeline starts from Thermo RAW, mzML or an aligned table. It includes a spreadsheet for biological metadata and injection order, local autosave with revision recovery, configurable internal standard normalization, pooled QC drift correction, feature screening, stratified PCA, order diagnostics and exports. ASCA+ and contrasts use the retained biological matrix after processing. An optional local Thermo converter is available separately. See the [walkthrough](README.md#run-a-study).

Embedded Java mass detection and local minimum resolution from mzmine 4.11.15, adapted ADAP building, multi-injection alignment, DDA spectra, exports and synthetic mzML walkthrough. Added saved ASCA+ evidence, workbook parsing, order sensitivity and ion links. Notebook import accepts percent-style headings and long dividers.

# METIR 0.1.0

First research preview. Includes the native Qt desktop, synthetic study, notebook and MZmine import, SIRIUS handoff, ASCA+, exploratory statistics, evidence review, PubChem, KEGG and NPClassifier clients, a French guide and the recorded interface tour.

Verified on Linux x86-64 with Python 3.12. The synthetic and fixture studies exercise the software. They do not establish clinical or biological validity. No unpublished study files are included.

## Reproducibility

Use the project file to preserve imported values, effect summaries, chosen candidates, review decisions and displays. Save original MZmine, SIRIUS, sample metadata and ASCA+ outputs separately. External database results can change. Independent samples are required. The supplied release workflow for other operating systems requires a GitHub repository with Actions enabled.
