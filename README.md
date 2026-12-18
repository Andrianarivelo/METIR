<p align="center"><img src="metir/static/mark.svg" width="72" alt="METIR logo"></p>
<h1 align="center">METIR Studio</h1>
<p align="center"><strong>Metabolomics exploration, interpretation and review</strong><br>
Follow an ion from an ASCA+ effect to its peak areas, structural candidates and supporting evidence.</p>
<p align="center"><a href="https://github.com/Andrianarivelo/METIR/releases/latest"><strong>Download METIR</strong></a> · <a href="#start-here">Install</a> · <a href="#your-first-five-minutes">First five minutes</a> · <a href="docs/TUTORIEL-FR.md">Tutoriel en français</a> · <a href="docs/METHODS.md">Methods and limits</a> · <a href="#for-developers">Build</a></p>

![A 35-second recording of the feature explorer, ASCA+, PCA, volcano, heatmap, chemical classes and review export](docs/tour.gif)

The recording uses the built-in **synthetic study**. No animal measurements, private notebooks or personal correspondence are bundled.

## New in the development build

**Pipeline** takes either an aligned table or a set of injections through sample matching, QC correction, feature screening, stratified PCA, ASCA+, contrasts and MS² review. The desktop saves project revisions locally. The stable v0.1.0 downloads predate this workflow. Use this checkout or the [current source](https://github.com/Andrianarivelo/METIR/archive/refs/heads/main.zip) with Python 3.12.

**Process LC-MS runs inside METIR.** The [embedded mzmine core](docs/MZMINE.md) reads mzML, builds chromatograms, resolves peaks and aligns injections. Choose **MZmine → Try two simulated runs**. Inspect the trace and DDA spectrum, then export areas or an MGF for SIRIUS. The desktop installer handles the Java runtime. This is a focused adaptation of selected mzmine modules under the [MIT licence](metir/mzmine/LICENSE.txt).

![From simulated injections to selected spectra in METIR](docs/lcms.gif)

**Evidence** opens saved ASCA+ summaries and full result workbooks. Compare estimates with and without injection order, export the figure ID lists and review possible ion relationships. See [methods](docs/METHODS.md) for the distinction between global tests and feature-level contrasts.

### Run a study

1. In **Pipeline**, enter a project name and select the polarity. Choose **Import MZmine table** to keep an existing alignment, or **Process injections** for Thermo RAW or mzML. A new alignment creates new IDs. Check the [RAW setup and limits](docs/MZMINE.md), inspect the chromatograms and review the presence threshold. For a table, open **MZmine → Feature map** to inspect aligned areas.
2. In **Metadata**, choose **Metadata** to load the biological table, then **Injection order** to join the acquisition sequence. Both accept XLSX, CSV and TSV. Choose the worksheet and matching key. Inspect unmatched entries and conflicts before **Apply metadata**. Preserve gaps in the sequence. Paste ranges from Excel, filter rows, fill visible cells, add columns or undo an edit. Choose **Factors** to define sample groups. Use **Sequence plot** to examine when each group was injected. Check QC, blank and exclusion labels.
3. In **Processing**, choose the internal standard, pooled QC label, dilution levels, drift settings and quality thresholds. **Theo · RPPOS** is available for the matching reference alignment. Confirm the standard before using the preset. **Process + PCA** runs both steps with progress and cancellation. Inspect the [feature audit, raw and corrected curves](docs/PREPROCESSING.md) and [QC and biological PCA plots](docs/STUDY_PCA.md). Export intermediate matrices, settings, scores and diagnostics as CSV. Use chart controls for SVG, PNG or PDF.
4. Check for group separation by injection order before interpreting **Statistics** or **ASCA+**. After processing, these tools use retained biological areas. Editing sample metadata clears affected results. Review features and export selected spectra for SIRIUS using the corresponding alignment.
5. Open **Projects** to resume a study. Click its saved version to inspect **Revisions** and open an earlier state as a copy. Use **Save** for a portable snapshot of the current analysis. Keep the original acquisition files, workbooks and external results separately.

## Start here

**Download a desktop app** and extract the whole archive. Keep `_internal` beside the executable. Python is bundled.

| Platform | METIR v0.1.0 | Launch |
| --- | --- | --- |
| Windows x64 | [Download ZIP](https://github.com/Andrianarivelo/METIR/releases/download/v0.1.0/METIR-Windows.zip) | Open `METIR.exe` |
| macOS on Apple silicon | [Download TAR.GZ](https://github.com/Andrianarivelo/METIR/releases/download/v0.1.0/METIR-macOS.tar.gz) | Run `./METIR` in the extracted folder |
| Linux x86-64 | [Download TAR.GZ](https://github.com/Andrianarivelo/METIR/releases/download/v0.1.0/METIR-Linux.tar.gz) | Run `./METIR` in the extracted folder |

The [release page](https://github.com/Andrianarivelo/METIR/releases/tag/v0.1.0) includes SHA-256 checksums. These builds have no publisher signature or Apple notarization. If your system blocks a binary, use the Python installer below. To check a packaged installation, run `.\METIR.exe --doctor` in Windows PowerShell or `./METIR --doctor` in a macOS or Linux terminal.

### Install from Python source

[Download the source kit](https://github.com/Andrianarivelo/METIR/archive/refs/heads/main.zip) and extract the whole ZIP into a writable folder. Install 64-bit [Python 3.12](https://www.python.org/downloads/) first. The installer uses a local `.venv` and needs internet for dependencies. Allow around 2 GB of free space. You need no administrator privileges for the Python environment.

| System | First run | Next time |
| --- | --- | --- |
| Windows | Double-click **Install METIR.cmd** | **Start METIR.cmd** |
| macOS | Run `python3 install.py` from Terminal in the extracted folder | `python3 run_metir.py` |
| Linux | Run `python3 install.py` | `python3 run_metir.py` |

**In VS Code**, open [run_metir.py](run_metir.py) and click **Run Python File**. The launcher prefers the project's `.venv`. If it is absent and the selected Python lacks RDKit or other core dependencies, the launcher looks for a Conda environment named `metir`. For debugging, select the installed environment directly. F5 offers **METIR Desktop** and **METIR Doctor**. On a fresh checkout without an environment, run `python install.py --no-launch` first.

If launch fails, run `python run_metir.py --doctor` or **Doctor.cmd**. On Linux, Qt may need the system EGL, xcb-cursor, NSS and audio libraries. A successful doctor check verifies imports, analysis, SVG rendering, static assets and a local listener. A graphical session is still needed for a native window.

The Windows desktop uses software compositing for web content to avoid flashing dialogs. This setting affects the display only. Restart the app after updating. To compare the graphics driver's default behavior, use `python run_metir.py --compositing auto`. On other platforms, try `--compositing software` if dialogs flicker. The `--browser` option opens the same local study library in your browser. Keep the terminal open while using it.

## Your first five minutes

1. **Explore a signal.** Open the demo and select POS 1042. The bright point follows the selected row. The dots on the right represent individual samples. Look at their spread before interpreting the difference in group means. Use ↑ and ↓ to move between rows.
2. **Ask what the model found.** Open **ASCA+** and switch from **Diet** to **Diet × Sex**. This changes the question from an average diet effect to whether the diet difference varies by sex. Select a contributor to return to its peak areas. The q value belongs to the whole effect.
3. **Explore a contrast.** Under **Statistics → Analysis settings**, select the reference and comparison. Start with **Complete only**. Examine PCA for outliers, then use **Volcano** and **Heatmap**. Click a point or row to inspect the feature. Use the chart download button for a scalable SVG.
4. **Review a structure.** Open **Evidence**. Compare the structure rank, score, MS² hit and class. **Get IUPAC** checks a full key in PubChem. **Classes → Classify structures** offers a batch of up to 25 unique structures through GNPS NPClassifier. Both actions request confirmation before sending identifiers. **Search** accepts a name, formula, PubChem CID, InChIKey or KEGG compound ID.
5. **Leave a decision.** Use **Review** to record why a candidate deserves follow-up. Click **Save** for a portable `.metir` project. Reopen via the study name. **Export** produces a review CSV, selected ID list or standalone HTML report, which can be printed to PDF. Save demo edits and hosted preview projects manually.

## Try a complete import

Use the [examples folder](examples). These files are deliberately tiny and simulated. The first import replaces the demo. Keep **POS** throughout this exercise.

| Step | File and action | Check |
| --- | --- | --- |
| 1 | Import `selection.ipynb` as a notebook. Under **Figures**, use `Diet contrast` and confirm the two IDs. | IDs 101 and 102 are selected. |
| 2 | Import `areas.csv` as MZmine, followed by `samples.csv` as metadata. | **Study** shows six aligned rows and eight samples. |
| 3 | Choose **ASCA+ → Fit model** with Diet and Sex. | Inspect two main effects and an interaction. |
| 4 | Choose **SIRIUS → Subset MGF** with `ions.mgf`. | Feature 101 is exported. ID 102 is reported as missing. |
| 5 | Import `structures.csv`, `classes.tsv` and `matches.tsv` under their respective SIRIUS formats. | POS 101 has two structure alternatives, a CANOPUS class and a library hit. |

For a tabular alternative to the notebook, use `selection.csv` in a fresh project. The toy MGF demonstrates routing only. Never use these fabricated fragments for identification.

## Bring a real study

- Open the downloaded original Gmail message as `.eml` or import the two `.ipynb` files separately. The importer reads saved outputs under 8, 9, 9bis and 9ter. It never runs code. Inspect every output. Enter image-only labels manually. Save plots as PNG in the notebook or use an explicit table for unsupported formats. Verify that labels are actual MZmine row IDs rather than positions in a filtered matrix.
- Import the **matching** aligned and filtered list per polarity. Use UTF-8 CSV, semicolon CSV or TSV. Provide `row ID`, `row m/z` and `row retention time` in minutes, plus optional `sample Peak area` or `datafile:sample:area` columns. The metadata sheet needs `sample` and one or two categorical factors. Use independent biological replicates.
- For an external alignment, export an MGF with `FEATURE_ID` in MZmine. Check polarity, MS² and the selected IDs. In SIRIUS, confirm instrument settings and run the external analysis. METIR prepares the subset and reads summaries.
- Import `structure_identifications`, `canopus_structure_summary` and `spectral_matches` as CSV or TSV. Check **Study** for unjoined IDs. Keep a project per aligned list pair. Save a copy before making corrections. [Methods and field names](docs/METHODS.md) cover analysis assumptions and ranking.

## For developers

The native shell uses PySide6 with an in-memory WebEngine profile and a loopback Python server. The renderer is plain JavaScript with inline SVG. No node build or CDN is needed.

| File | Responsibility |
| --- | --- |
| [metir/io.py](metir/io.py) | Polarity keys, schema handling, ranked candidates, MGF routing |
| [metir/raw.py](metir/raw.py), [metir/lcms.py](metir/lcms.py) | Local Thermo RAW conversion, feature extraction and alignment |
| [metir/metadata.py](metir/metadata.py), [metir/preprocess.py](metir/preprocess.py) | Sample identity, normalization, drift correction and feature audit |
| [metir/study_pca.py](metir/study_pca.py) | QC and subset PCA, order diagnostics and multiple testing |
| [metir/workspace.py](metir/workspace.py), [metir/workflow.py](metir/workflow.py) | Versioned studies and cancellable analyses |
| [metir/notebook.py](metir/notebook.py) | Passive notebook and MIME reading, text suggestions |
| [metir/stats.py](metir/stats.py) | ASCA+, permutation tests and exploratory statistics |
| [metir/chem.py](metir/chem.py) | RDKit checks, reference hints and external queries |
| [metir/static](metir/static) | Charts, navigation and review state |
| [metir/server.py](metir/server.py) | Local APIs, job progress, packaged resources and download routes |

After activating the environment, run the following commands.

```sh
python -m pip install -e ".[test]" pyinstaller
python -m pytest -q
python tools/build.py
```

The build produces `dist/METIR`. Run the packaged binary with `--doctor`. The [release workflow](.github/workflows/release.yml) targets Linux, macOS and Windows. A manual run builds artifacts. A pushed version tag triggers publication only after successful builds on all platforms. Source kits containing `METIR.bundle` can restore history with `git clone METIR.bundle METIR-checkout`.

## Data handling

The desktop stores completed changes for real projects in `~/.metir/studies.sqlite3`. This includes imported sample information and previous revisions. Protect the file accordingly. A portable `.metir` contains the current snapshot and activity log. Version recovery uses the local database. A hosted preview processes imports on the preview computer and requires manual saving. Save the project in an approved location and open only trusted project files. Each base64-encoded table or notebook input must be below 85 MiB and the combined JSON request below 128 MiB. Large studies can require subsetting first. Raw transfers are binary and have separate [limits](docs/MZMINE.md). The service has no built-in authentication. Keep its default loopback binding outside a protected environment.

A database query sends the entered search term. PubChem naming sends a full InChIKey. NPClassifier sends candidate SMILES. External websites receive their search terms when opened. You can skip all network features and review previously exported results offline.
