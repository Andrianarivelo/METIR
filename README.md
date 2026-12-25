<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="metir/static/mark.svg">
    <img src="docs/metir.gif" width="96" height="96" alt="METIR molecular logo">
  </picture>
</p>
<h1 align="center">METIR Studio</h1>
<p align="center"><strong>Metabolomics exploration, interpretation and review</strong><br>
From LC-MS injections to biological questions. Compare metabolite sets, inspect ASCA+ effects and review molecular evidence on your desktop.</p>
<p align="center"><a href="docs/MANUAL.md"><strong>Illustrated manual</strong></a> · <a href="#start-here"><strong>Install METIR</strong></a> · <a href="#install-with-conda">Conda</a> · <a href="#animated-tutorials">Animated tutorials</a> · <a href="#try-the-new-tools">New tools</a> · <a href="#your-first-five-minutes">Quick tour</a> · <a href="docs/TUTORIEL-FR.md">Tutoriel en français</a> · <a href="docs/METHODS.md">Methods</a> · <a href="#for-developers">Build</a></p>

## Start here

**[METIR Studio v0.7.0](https://github.com/Andrianarivelo/METIR/releases/tag/v0.7.0)** includes Python, Java, embedded mzmine processing and a searchable library of 33,352 ChEBI records. Choose one download for your computer.

| Platform | Download | How to install |
| --- | --- | --- |
| Windows x64 | [**Windows Setup (.exe)**](https://github.com/Andrianarivelo/METIR/releases/download/v0.7.0/METIR-Windows-x64-Setup.exe) · about 290 MB | Run Setup, then open **METIR Studio** from Start. Installs for your account. |
| Mac with Apple silicon | [**Mac Apple silicon (.dmg)**](https://github.com/Andrianarivelo/METIR/releases/download/v0.7.0/METIR-macOS-arm64.dmg) · about 315 MB | Open the image, drag **METIR** into **Applications** and eject the image. |
| Mac with an Intel processor | [**Mac Intel (.dmg)**](https://github.com/Andrianarivelo/METIR/releases/download/v0.7.0/METIR-macOS-x86_64.dmg) · about 340 MB | Drag **METIR** into **Applications** and eject the image. |
| Ubuntu 24.04 x86-64 | [**Ubuntu installer (.deb)**](https://github.com/Andrianarivelo/METIR/releases/download/v0.7.0/METIR-Linux-amd64.deb) · about 380 MB | Open with the software installer or run `sudo apt install ./METIR-Linux-amd64.deb` in Downloads. |
| Linux x86-64, no admin access | [**Portable Linux (.tar.gz)**](https://github.com/Andrianarivelo/METIR/releases/download/v0.7.0/METIR-Linux-x86_64.tar.gz) · about 360 MB | Extract the entire folder, then run `./METIR/METIR`. Requires glibc 2.39+ and compatible desktop libraries. |

On a Mac, check **Apple menu → About This Mac**. An M-series chip uses the Apple silicon download. Both Mac builds are tested on macOS 15.

Windows Setup is unsigned and the Mac apps have ad hoc signatures without Apple notarization. If your system blocks a download, use the [Conda instructions](#install-with-conda).

[SHA-256 checksums](https://github.com/Andrianarivelo/METIR/releases/download/v0.7.0/SHA256SUMS) · [Verify your installation](#prebuilt-desktop-apps) · [Build and test results](https://github.com/Andrianarivelo/METIR/actions/workflows/release.yml)

> **New in v0.7.0** · [Auto-match](#identify-features) ranks and pins names for your ions. Its [Open-world odds](#how-sure-is-this-name) workflow states one confidence per ion and can answer "none of these". This release also adds a [study manager](#save-and-resume-a-study) with linked file auto-save, **Doctor** for databases and tools, and [animated tutorials](#animated-tutorials). [All changes](CHANGELOG.md)

**First launch** opens a synthetic study. Choose **Tour** for a guided visit or try **Search → Scan offline** to investigate feature 1042. [Follow the walkthrough](#try-the-new-tools) to compare groups and explore unusual samples. Thermo RAW files need a [separate converter](docs/MZMINE.md#thermo-raw-setup).

**[Read the illustrated user manual](docs/MANUAL.md)** · [Format guide](docs/MANUAL.md#choose-a-starting-point) · [Pathways](docs/MANUAL.md#compare-pathways-and-learned-groups) · [Compare blocks](docs/MANUAL.md#compare-molecular-blocks) · [Style a plot](docs/MANUAL.md#style-a-plot) · [Assemble a figure](docs/MANUAL.md#assemble-a-figure)

### Add databases and tools

1. Open **File → Doctor and setup**. The first check is offline. Select **Databases** or **Select all**, check the estimated size, then choose **Install selected**. Retry after an interruption to skip completed components.
2. For Open-world odds, open **Search → Settings → Reference libraries** and choose **Download GNPS2 collections** (2.3 GB, once). Doctor doesn't download this optional library.
3. Keep the desktop profile on a local NTFS volume on Windows. The private model environment needs directory links. Allow several GB for models and runtimes. Some tools require separate accounts. Import authorized METLIN and experimental HMDB spectra from **Search → Settings**. No spectra are submitted by Doctor.

### Save and resume a study

- Open **File → Study manager** or click the study name. Filter local studies and recent files, open a study, save a copy or restore a revision as a separate study.
- **Save as** links a desktop file. **Ctrl+S** updates both `study.metir` and `study.metadata.json`. Open the `.metir` file to resume. The JSON companion records settings, input names, counts and a SHA-256 checksum. Treat both files as study information. Keep the original raw data for reprocessing.
- **File → Auto-save linked studies** updates both files after edits. It starts off. Local recovery revisions continue independently for non-demo studies. File pickers remember the most recently used folder. In a browser, allow multiple downloads for the study and its metadata. The hosted preview cannot update local files.
- Save after a job finishes and apply any open settings form. Studies retain both polarities, metadata, analysis results, candidate rankings, pins, notes, editable figure panels and plot styles. Use **Save as** if an external program has changed the linked file.

### Install from source

For Conda, VS Code or a local Python environment, [download main](https://github.com/Andrianarivelo/METIR/archive/refs/heads/main.zip) and extract it, or update your existing checkout. For the exact source used to build the installers, download the [v0.7.0 source ZIP](https://github.com/Andrianarivelo/METIR/archive/refs/tags/v0.7.0.zip). Open a terminal in the folder containing `install.py` and `environment.yml`.

Choose [Conda](#install-with-conda) or [Python 3.12](#install-with-python). Both installers download the dependencies, run **METIR Doctor** and open the desktop window. The Java runtime for the [embedded mzmine modules](docs/MZMINE.md) is supplied automatically. Allow several GB of free space for installation and extra space for your study files.

On Windows, double-click **Install METIR.cmd** for the core app or **Install all.cmd** for the app, available reference libraries and local tools. From a terminal with Python 3.12, use `python install.py --databases` for the core app and databases, or `python install.py --all` to add the available tools. **Doctor.cmd** and `python run_metir.py --doctor` check the installation.

### Install with Conda

In a Miniforge or Anaconda prompt, or a terminal with Conda available, run this once from the extracted folder.

```sh
python install.py --conda
```

The installer creates a **`metir`** environment with Python 3.12. If that name already exists, it updates the environment in place. [environment.yml](environment.yml) uses conda-forge for Python and pip. Pip installs METIR and its dependencies from [pyproject.toml](pyproject.toml) in editable mode, so keep this source folder in place.

To launch METIR again, open a terminal in the same folder and run these two commands.

```sh
conda activate metir
python run_metir.py
```

**After pulling changes**, run `python install.py --conda --no-launch` to refresh dependencies and run the doctor without opening a window. To check the environment at any time, run `conda run -n metir python run_metir.py --doctor`. The interpreter path should point to the `metir` environment.

<details>
<summary>Use Conda directly or choose a separate environment for another checkout</summary>

For a fresh installation, the equivalent manual steps are below. Skip these if you already used the installer. To keep a second checkout isolated, replace `metir` in both commands with a different environment name.

```sh
conda env create -n metir -f environment.yml
conda activate metir
python run_metir.py --doctor
python run_metir.py
```

For a custom environment name, refresh dependencies with `conda env update -n YOUR_ENV -f environment.yml`. Run the command from the source directory so the editable install points to the right checkout.

</details>

### Install with Python

Install 64-bit [Python 3.12](https://www.python.org/downloads/). The standard installer creates a private `.venv` inside the project folder. Use the same folder for future launches.

| System | First run | Next time |
| --- | --- | --- |
| Windows | Double-click **Install METIR.cmd** | **Start METIR.cmd** |
| macOS or Linux | `python3 install.py` | `.venv/bin/python run_metir.py` |

### VS Code and troubleshooting

1. Open the source folder and run either installer. Add `--no-launch` to stop after the checks.
2. Run **Python: Select Interpreter** and choose the **metir** Conda environment or the local **.venv**. METIR respects a selected Conda interpreter even when a local `.venv` exists.
3. Open [run_metir.py](run_metir.py) and click **Run Python File**. With the Python Debugger extension, F5 also offers **METIR Desktop** and **METIR Doctor**.

If Conda is missing, open a Miniforge or Anaconda prompt or [install Miniforge](https://github.com/conda-forge/miniforge#installation). With your environment active, run `python run_metir.py --doctor` to check Python, Qt, RDKit, the offline library, the embedded mass detector, the sample analysis and the local server. On Windows, **Doctor.cmd** starts the diagnostic launcher.

For display problems, try `python run_metir.py --browser` in the active environment and keep the terminal open. The browser connects to a local Python process. Linux desktops may need EGL, xcb-cursor, NSS and audio libraries.

The Windows desktop uses software compositing for web content to avoid flashing dialogs. This setting affects the display only. Restart the app after updating. To compare the graphics driver's default behavior, use `python run_metir.py --compositing auto`. On other platforms, try `--compositing software` if dialogs flicker. The `--browser` option opens the same local study library in your browser. Keep the terminal open while using it.

## Animated tutorials

These short recordings use synthetic data. Expand a tutorial to watch it. The gold outline marks the next control.

<details>
<summary><strong>From a peak table to Study PCA</strong> · 21 seconds</summary>

1. In **Pipeline**, choose **Import MZmine table** and open [examples/areas.csv](examples/areas.csv).
2. Check the eight sample rows in **Metadata**. This small practice table has no pooled controls. Leave QC screening off for this example.
3. In **Processing**, select **Process + PCA**. Check that all six features remain and that a PCA fit is available.
4. Open **Study PCA**. Inspect the sample scores for unusual points and check how much variation the displayed components explain.

![Import the example table, inspect the sample sheet, process the features and view PCA scores](docs/tutorials/process-pca.gif)

</details>

<details>
<summary><strong>Why did Auto-match pin this molecule?</strong> · 27 seconds</summary>

1. This separate example includes simulated fragments, a reference spectrum and a retention-time standard. For your own data, attach the measured MGF, reference MSP and standards table under **Search → Settings → Study evidence**.
2. Choose **Evidence tiers** and **Strong only**. Save the settings and run **Auto-match**. To inspect every feature while preserving existing assignments, choose **Review all**.
3. Select **Strong only** in the results. Three ions have candidates in this recording. Only the caffeine example passes all checks for an exact pin.
4. Compare **Ranked candidates**. Select **?** beside **MS² library** to read the fragment evidence in the right panel. A high score alone cannot identify a molecule.

![Choose Evidence tiers, review the caffeine candidate and open the explanation for its fragment match](docs/tutorials/auto-match.gif)

[Compare the four matching workflows and pinning policies](docs/AUTO_MATCH.md)

</details>

## Try the new tools

### How sure is this name?

**Open-world odds** is one of four Auto-match workflows. It states one confidence per ion, for example 96%, and "none of these" is always a possible answer.

- It compares the measured MS² spectrum with reference spectra.
- It cuts each candidate structure with **virtual scissors** and checks whether the pieces explain the fragments. This also works for a compound without a reference spectrum.
- It pins a name from 85% confidence. When the databases list several stereoisomers, the name says "(isomer not resolved)". MS² doesn't measure stereochemistry, so a name without this mark can still be the wrong stereoisomer.

![Choose Open-world odds, run Auto-match and compare a pinned name, a name with an open isomer and an ion that stays unpinned](metir/static/guide-odds.gif)

1. Link your MS² spectra on the **SIRIUS** page with **Link RAW or mzML** or **Attach MGF**. Runs processed on the **MZmine** page already include them. The built-in demo has no MS² spectra, so its ions stay **Not judged**.
2. Open **Search → Settings** and choose **Open-world odds** under **Identification workflow**.
3. For more matches, choose **Download GNPS2 collections** under **Reference libraries** (2.3 GB, once). This doubled the correct pins in our test.
4. Save the settings and run **Auto-match**. Select an ion and read **What the odds rest on**.
5. When errors are costly, set **Min confidence** to 0.95. **Strict** does the same and also narrows the mass window to 3 ppm.

**How well does it work?** We asked 4,476 public spectra. The databases listed the true structure for about 2,700 of them. These were asked a second time with that structure removed. Every pin in that round counts as an error. Both workflows had the same reference spectra.

| Workflow and library | Right pins | Errors | Precision |
| --- | ---: | ---: | ---: |
| Evidence tiers, GNPS | 148 | 34 | 81% |
| **Open-world odds, GNPS** | **336** | 36 | **90%** |
| Evidence tiers, extended library | 406 | 76 | 84% |
| **Open-world odds, extended library** | **687** | 75 | **90%** |

Right means the correct atom connections, not the stereochemistry. Most ions stay unpinned: the odds pinned the right name for 12% of the answerable spectra with GNPS and 25% with the extended library. Evidence tiers received the extended spectra only for this comparison. In METIR only Open-world odds reads that library.

**Know the limits.** Part of the gain comes from naming compounds with an open stereoisomer. With the extended library the stated confidence was about 3 points too high, and it was much too high for rare compounds. Precursor masses and isotope signals were simulated. The older workflows ran without MS2Query and SIRIUS. All test spectra came from pure compounds, so confirm important names with a standard. [Read the full test](docs/ANNOTATION_VALIDATION.md#open-world-odds) · [How it decides](docs/AUTO_MATCH.md#open-world-odds) · [Tutoriel en français](docs/TUTORIEL-FR.md#demander-une-seule-probabilité-par-ion)

### Which candidates agree across RPOS and RNEG?

Open **Combine** in the synthetic demo and choose **Combine modes**. Cholic acid links two different row IDs. Hypoxanthine needs review because the specimen profiles disagree. Follow either ion to its original measurement. Choose **Try simulated ion families and shared pathways** to see an example with matched panels and three related ions.

![Compare RPOS and RNEG, inspect the matching tolerances and read pathway coverage](metir/static/guide-dual.gif)

Use a shared specimen field, compare saved ASCA+ contrasts or test the same compounds in both modes. Keep tentative neutral-mass matches separate from full InChIKey agreement. Download the illustrated French report and the complete CSV audit. [Follow the walkthrough](docs/MANUAL.md#combine-rpos-and-rneg) · [Tutoriel en français](docs/TUTORIEL-FR.md#combiner-rpos-et-rneg) · [LC-MS timings and RT correction](docs/MZMINE.md#performance-and-retention-time-correction).

### Does a whole pathway change, or just a few members?

1. Open **Pathways** in the synthetic POS demo. Keep **Diet**, **Control** and **Enriched**, then click **Compare sets**.
2. Select **Aromatic amino acids**. The average score is higher in the Enriched group, but the individual members move in opposite directions. Read the omission check to see how much the result depends on each member.
3. Switch to **Group means** for a heatmap or **Enrichment** for an overrepresentation test. Click an ion ID to verify the evidence. Use **Edit as block** to keep a group for further review.

![Comparing pathway panels and exploring groups learned with a neural map](metir/static/guide-pathways.gif)

The 24 offline panels cover selected compounds. Import your own tab-separated lists, compare saved blocks, cluster profiles by Spearman correlation or train a small local self-organizing map. Check any learned groups on independent data. These analyses cannot establish pathway activation or flux. [Read the tutorial and assumptions](docs/MANUAL.md#compare-pathways-and-learned-groups).

**Try a sensitivity check.** [Open the four-panel example (PDF)](docs/pathways-example.pdf) or [download the SVG, PDF, PNG and four CSVs](https://raw.githubusercontent.com/Andrianarivelo/METIR/main/docs/pathways-example.zip). To reproduce it, select **KEGG GMT** and load [demo-panels.gmt](examples/demo-panels.gmt) in the synthetic POS study. Keep the default Diet comparison and standardized score. This example tests four custom sets, so its adjusted q values can differ from the built-in panel analysis.

The three-member aromatic score differs by +0.64 between diets. Select **Phenylalanine and tyrosine** to see how omitting tryptophan changes the difference to −0.02. To inspect the contributing ions, select **Aromatic amino acids → Edit as block**, name the block and click **Apply**. Open it under **Blocks → Inside a block**. The ion tests there cover all 158 original features.

### Find the features driving each molecular block

1. Open **Blocks** in the synthetic demo. Read the wheel from the outside in to see detection, direction of change, statistical significance and your biological review.
2. Select **Amino acids**. Five of the 13 tested features pass the default Benjamini–Hochberg cutoff of q < 0.05. Compare the ranked changes with sample PCA and individual peak areas.
3. Select **Review this block**. Compare **Detected + significant**, **Other tested** and **Untested**. Use **Of interest** or **Background** to record your judgment and the evidence behind it. A low q alone cannot establish biological relevance.
4. Choose **Edit blocks** to combine families or paste feature IDs. Save your project to keep the assignments and notes. [Follow the illustrated walkthrough](docs/MANUAL.md#compare-molecular-blocks).

Counts refer to ion features. Multiple ions can come from one molecule. Check **Evidence → Ion links** and the fragment spectra before reporting unique compounds.

![Comparing molecular families, inspecting PCA and individual measurements, then assigning a custom block](metir/static/guide-blocks.gif)

[View a four-panel example (PDF)](docs/blocks-example.pdf) · [Download the vector figures, 300 DPI PNG and four plotted CSVs](https://raw.githubusercontent.com/Andrianarivelo/METIR/main/docs/blocks-example.zip)

### Prepare a figure with its data

In **Explore**, click **Style** below a plot. Choose a palette, adjust text and markers, edit a label or set heatmap limits. **Copy style** transfers the appearance to another panel. **Add to board** lets you arrange up to eight charts from different pages of the same study.

![Style two panels, switch layouts and download a figure with its plotted data](metir/static/guide-board.gif)

Choose **Export → Figure board** to revisit the layout. **All + CSV.zip** includes vector PDF, editable SVG, sized PNG and one CSV per panel. The study saves the board. Re-add panels after rerunning the analysis to refresh their values. [See the styling and export tutorial](docs/MANUAL.md#style-a-plot).

### Work with other instruments and software

- **Pipeline → Process injections** reads mzML, mzXML and mzData with scan polarity, classic ANDI-MS NetCDF and MS¹ centroid tables. It also reads supported Thermo RAW files through a separate converter. [Check requirements and units](docs/MANUAL.md#process-injections).
- **Import** accepts OpenMS featureXML and consensusXML and mzTab-M features. Choose **Map columns** to import XCMS, MS-DIAL or custom matrices. [Try the example](docs/MANUAL.md#map-a-custom-table).
- **MZmine → Browse spectra** opens MGF, MSP, MS2, DTA and simple peak lists. Compare a pair, filter peaks and download the measured intensities. [Follow the spectrum tutorial](docs/MANUAL.md#inspect-spectra).

### Explore the synthetic study

Open the **synthetic demo** in POS mode. Choose **Tour** for the 21-step walkthrough or **Guide** to start at a chapter. Press Esc to return to your original page. The tour leaves your project unchanged.

![A 42-second walkthrough of metadata presets, offline ChEBI scanning, effect intervals, score associations and neural views](docs/discovery.gif)

| Question | Try this in the demo |
| --- | --- |
| What could feature 1042 be? | Choose **Search → Scan offline** with the protonated adduct at 5 ppm. Filter for `1042`. Several structures fit. Compare the full InChIKey with the current candidate before choosing **Pin hypothesis**. |
| Does the diet effect persist after accounting for sex? | Open **Insights**. Choose **Diet**, **Control** as reference, **Enriched** as comparison and **Sex** under **Adjust for**. Enter anchor `1042`, select `score_test` and click **Run insights**. Compare model and unadjusted estimates in **Effects**. |
| Are weak or missing signals driving differences? | Select an ion in the **MA plot** to see individual animals. In **Detection**, compare the fractions of positive measurements. |
| Which ions change together? | Open **Co-variation**. Click a neighbor to inspect the paired values. Check adducts, retention time and shared drift. |
| Does a score track an ion within the design? | In **Scores**, compare features 1042 and 1079. The demo builds `score_test` partly from ion 1042. Notice how separated groups in the raw scatter can hide a weak adjusted association for 1079. |
| Are several hits from the same class? | Choose **Families** and select a row to inspect its members. Check whether several ions could come from one molecule. |
| Which samples deserve another look? | Select a point in **Neural map**. Inspect the ions with the largest reconstruction errors. Check the original traces before excluding samples. |
| Is apparent separation stronger than chance? | **Prediction** compares held-out classifier scores against 39 full refits with shuffled labels. Check for confounding and use independent validation. The synthetic study deliberately has strong separation. |

Charts export to SVG, PNG, vector PDF and plotted CSV. **View CSV** exports all results for the current Insights tab. **Matches CSV** exports the current filtered scan across all pages. **Export → HTML report** includes the last comparison and pinned hypotheses. The desktop saves pins separately from SIRIUS candidates.

### Edit metadata like a spreadsheet

- **Presets** adds fields for a plasma, diet or treatment study. Click a cell to choose a suggested value or type your own. **Columns** adds or renames custom fields.
- **Shift + click** selects a range. Use Ctrl+C and Ctrl+V for blocks, Ctrl+D to fill down or Ctrl+R to fill right. **Pattern** previews repeated labels in visible row order. Undo is available.
- **Paste table** joins a table with headers by ID, even if its rows are out of order. Import a real alignment first. Confirm the matches and any replacements. Check **Factors** and **Sequence plot** before fitting.
- For aligned tables, metadata, SIRIUS summaries and ASCA+ selections, choose CSV, TSV, text, XLSX, ODS, JSON, JSONL or NDJSON. Metadata lets you select a worksheet. Other tabular imports read the first sheet. Full ASCA+ results retain their dedicated workbook or contrast CSV format.

Read the [discovery guide](docs/DISCOVERY.md) for worked input examples, analysis assumptions and neural model limits. Neural views train locally using NumPy. They need no account, external model service or GPU.

### Offline database and evidence

Search the [ChEBI](https://www.ebi.ac.uk/chebi/) subset by name, chemical class, formula, InChIKey, KEGG compound ID or ChEBI ID. Scan a single m/z, selected ions, retained features or all measured ions. Choose plausible adducts and set the tolerance using your instrument calibration. Compare signed ppm errors and inspect alternative structures. **A mass match is a hypothesis.** Confirm it using MS² and a retention-time reference standard.

The ChEBI curation team and contributors at EMBL-EBI provide release 258 under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). METIR filters curated neutral records, shortens annotations and checks and normalizes structures using RDKit. See [coverage and changes](docs/DISCOVERY.md#source-and-coverage) and the [attribution](metir/data/NOTICE.txt).

## Identify features

Use **Search → Auto-match** to rank candidates or **ASCA+ → Match significant** to search only features that pass the selected effect’s cutoff. Choose **Review all** to inspect every feature in the polarity while preserving current pins.

1. Open **Overview** and select **Good**, **Average**, **Poor** or **Near significance** to see the corresponding ions.
2. Select **Review** at the right of a row. Compare structures, families, database records and evidence. **Next check** suggests how to resolve uncertainty.
3. Choose **Pin manually** or **Replace pin**. Live labels and the overview follow your choice. The original evidence scores and feature q values stay intact.

![Review a synthetic run, inspect structures and see how a manual pin affects the list](metir/static/guide-matching.gif)

The [matching guide](docs/AUTO_MATCH.md#review-a-molecule) explains the grades, cutoff window and CSV. The [offline guide](docs/MANUAL.md) includes 16 animated tutorials.

Choose **Search → Settings → Identification workflow**. **Combined evidence** is the default. **Classic database workflow** checks reference coverage and combined spectral similarity. **Evidence tiers** prioritizes paired standards and experimental spectra, tests competing structures and reports classes separately. **Open-world odds** states how likely the first candidate is right, with "none of these" as a possible answer, and also scores compounds without a reference spectrum. All four support **ASCA+ → Match significant**. See [criteria, data formats and limitations](docs/AUTO_MATCH.md#evidence-tiers) and the [validation of Open-world odds](docs/ANNOTATION_VALIDATION.md#open-world-odds).

The desktop fetches missing enabled HMDB and GNPS indexes (about 40 MB together), [LIPID MAPS structures](https://lipidmaps.org/databases/lmsd/download) (about 4 MB) and the [MS-DIAL lipid atlas](https://doi.org/10.5281/zenodo.10953284) for linked spectra (about 25 MB positive or 40 MB negative). METIR verifies both compressed and expanded [reference indexes](https://drive.google.com/drive/folders/1LockRNohtcdm29wR68Au63QKfKiqYLEo) and falls back to larger publisher downloads if needed. The lipid indexes are filtered conversions of LMSD and Hiroshi Tsugawa's Lipidblast VS69 under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). METIR caches completed local MS2Query and MIST outputs under `~/.metir/cache`. Reruns check the spectrum, polarity, model release, model settings and MIST candidate set, then recompute scores and decisions. The cache contains model outputs and input hashes. Delete this cache with METIR closed to force fresh predictions. Import authorized METLIN exports and the separate HMDB experimental MS² archive in Settings. Disable automatic downloads to work offline.

**HMDB searches human candidates for every species**, including rat and mouse. The HMDB button in Search shows features with a direct hit. Adjust the human bonus independently of [rodent evidence](metir/data/RODENT_NOTICE.txt). [HMDB](https://hmdb.ca/about) is available for noncommercial use with attribution. Commercial users need permission.

For a CSV alignment, open **SIRIUS** to attach the original RAW or mzML runs or a measured MGF. **Match MS² locally**, **Search → Auto-match** and **ASCA+ → Match significant** automatically run [MIST](https://github.com/coleygroup/MIST) on compatible positive spectra. First-use setup downloads about 480 MB when downloads are enabled. Install [MS2Query](https://github.com/iomega/ms2query) once per polarity for compatible library hits and separate analogs. The embedded MZmine run stays local. SIRIUS web analysis is a separate action that needs permission each time.

**Good** requires a corroborated experimental match. For measured positive spectra the library route requires MIST agreement, including separation from competing structures when present. **Methods & validation** exports the exact rule and measures coverage and precision on a separate blinded panel. See the [decision rule and reference checks](docs/AUTO_MATCH.md#what-qualifies-as-good).

## Run a study

1. In **Pipeline**, enter a project name and select the polarity. Choose **Import MZmine table** to keep an existing alignment, or **Process injections** for [supported scan formats](docs/MANUAL.md#scan-formats). A new alignment creates new IDs. Check the [RAW setup and limits](docs/MZMINE.md), inspect the chromatograms and review the presence threshold. For a table, open **MZmine → Feature map** to inspect aligned areas.
2. In **Metadata**, choose **Metadata** to load the biological table, then **Injection order** to join the acquisition sequence. Both accept XLSX, ODS, CSV, TSV, JSON and JSON Lines. Choose the worksheet and matching key. Inspect unmatched entries and conflicts before **Apply metadata**. Preserve gaps in the sequence. Paste ranges from Excel, filter rows, fill visible cells, add columns or undo an edit. Choose **Factors** to define sample groups. Use **Sequence plot** to examine when each group was injected. Check QC, blank and exclusion labels.
3. In **Processing**, choose the internal standard, pooled QC label, dilution levels, drift settings and quality thresholds. **Theo · RPPOS** is available for the matching reference alignment. Confirm the standard before using the preset. **Process + PCA** runs both steps with progress and cancellation. Inspect the [feature audit, raw and corrected curves](docs/PREPROCESSING.md) and [QC and biological PCA plots](docs/STUDY_PCA.md). Export intermediate matrices, settings, scores and diagnostics as CSV. Use chart controls for SVG, PNG or PDF.
4. Check for group separation by injection order before interpreting **Statistics**, **Insights** or **ASCA+**. After processing, these tools use retained biological areas. Editing sample metadata clears affected results. Review features and export selected spectra for SIRIUS using the corresponding alignment.
5. Open **Projects** to resume a study. Click its saved version to inspect **Revisions** and open an earlier state as a copy. Use **Save** for a portable snapshot of the current analysis. Keep the original acquisition files, workbooks and external results separately.

## Try LC-MS processing

From the opening demo, select **MZmine → Try two simulated runs**. Expect three aligned ions. Select ion #2 to view its chromatogram and fragment spectrum. Ion #3 appears in just one injection. **Areas CSV** exports the table and **All MS² · MGF** exports the representative spectrum for SIRIUS.

![20-second demonstration of embedded LC-MS processing, peak inspection and MS² export](docs/lcms.gif)

The demos and recordings use synthetic data. To follow the next tour, click the study name and choose **Example**.

## Your first five minutes

**Page help** follows the current tool and result tab. Select a numbered heading with a target icon to highlight its chart or control. Choose **Key terms** for definitions, then **Page help** to return to the steps. Use **Hide** or **Esc** to collapse the panel. The vertical **Help** ribbon on the right opens it again. Narrow windows start with the ribbon.

Open **More detail** for examples and checks. **Step help** follows setup dialogs, including the import format, metadata preview, model design, Auto-match thresholds and chart export. Select a setting to see its explanation. In Search, choose a candidate and select **?** beside an evidence check to see its meaning and the points it earned. The explanation uses the completed run’s settings. Saving new thresholds changes the next run.

![A 35-second recording of the feature explorer, ASCA+, PCA, volcano, heatmap, chemical classes and review export](docs/tour.gif)

1. **Explore a signal.** Open the demo and select POS 1042. The bright point follows the selected row. The dots on the right represent individual samples. Look at their spread before interpreting the difference in group means. Use ↑ and ↓ to move between rows.
2. **Ask what the model found.** Open **ASCA+** and switch from **Diet** to **Diet × Sex**. This changes the question from an average diet effect to whether the diet difference varies by sex. Select a contributor to return to its peak areas. The q value belongs to the whole effect.
3. **Explore a contrast.** Under **Statistics → Analysis settings**, select the reference and comparison. Start with **Complete only**. Examine PCA for outliers, then use **Volcano** and **Heatmap**. Click a point or row to inspect the feature. Use the chart download button for a scalable SVG.
4. **Review a structure.** In **Explore**, select an ion and open its **Evidence** tab. Compare the structure rank, score, MS² hit and class. **Get IUPAC** checks a full key in PubChem. **Classes → Classify structures** offers a batch of up to 25 unique structures through GNPS NPClassifier. Both actions request confirmation before sending identifiers. **Search** accepts a name, formula, PubChem CID, InChIKey or KEGG compound ID.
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

| Starting point | Workflow |
| --- | --- |
| New acquisitions | Start a clean study and use **MZmine → Set up processing**. Choose [supported injections](docs/MANUAL.md#scan-formats) in one polarity. Tune thresholds using blanks and pooled QC. Convert other vendor formats first. See the [LC-MS guide](docs/MZMINE.md) for supported spectra and limits. |
| Existing MZmine alignment | Import the original aligned table with `row ID`, `row m/z`, `row retention time` in minutes and optional sample peak areas. Preserve the initial IDs when revisiting an ASCA+ analysis. A fresh alignment assigns new IDs. |
| Saved ASCA+ analysis | Import a saved `.ipynb` or an `.eml` with attached notebooks. Review sections 8, 9, 9bis and 9ter in **Figures**. METIR reads saved outputs without running notebook code. Check image labels against the original tables. |
| Full ASCA+ results | Under **Evidence**, import the results workbook with `Contrasts_all_features` or a full contrast CSV per polarity. Compare paired estimates before and after injection-order adjustment. Use **Figure IDs** to export selections and **Ion links** to review possible related ions. |
| SIRIUS results | Link measured spectra and choose **Run SIRIUS + match** or import existing structure identifications, CANOPUS classes and spectral matches. Use **Study** to check unmatched IDs. |

Import the two polarities separately, then use [Combine](docs/MANUAL.md#combine-rpos-and-rneg) to compare them. For statistics, match metadata sample names to the area columns or full injection filenames. Use independent biological replicates and check the [methods and limits](docs/METHODS.md) before interpreting effects or assigning identities. The embedded mzmine subset is adapted under the [MIT licence](metir/mzmine/LICENSE.txt).

## Prebuilt desktop apps

[Download an installer](#start-here) and save a copy of important projects before upgrading. Keep portable installations together with their `_internal` folder. Projects and revision history are stored separately from the app.

To check the download, compare the SHA-256 hash of your file with its entry in [SHA256SUMS](https://github.com/Andrianarivelo/METIR/releases/download/v0.7.0/SHA256SUMS). Use `Get-FileHash .\METIR-Windows-x64-Setup.exe` in PowerShell, `shasum -a 256 METIR-macOS-*.dmg` on macOS, or `sha256sum METIR-Linux-*` on Linux.

After installing, run **Doctor** in a terminal to verify the offline library, the embedded mass detector, the desktop dependencies and the sample analysis.

| Installation | Command |
| --- | --- |
| Windows PowerShell, default location | `& "$env:LOCALAPPDATA\Programs\METIR\METIR.exe" --doctor` |
| Either Mac in Applications | `/Applications/METIR.app/Contents/MacOS/METIR --doctor` |
| Ubuntu package | `metir --doctor` |
| Portable Linux from the extraction directory | `./METIR/METIR --doctor` |

**Reproducing a structure check** — Keep the Doctor output with your analysis. RDKit versions may differ by platform. All five downloads include the same ChEBI 258 index.

Replace `--doctor` with `--smoke-test` to open an isolated demo, run an offline search, draw the 158-feature Insights plot, inspect molecular blocks, PCA, area distributions and pathway panels, then close automatically. Use `--browser` if the desktop renderer has display problems.

## For developers

The native shell uses PySide6 with an in-memory WebEngine profile and a loopback Python server. The renderer is plain JavaScript with inline SVG. No node build or CDN is needed.

| File | Responsibility |
| --- | --- |
| [metir/lcms.py](metir/lcms.py) and [metir/mzmine](metir/mzmine) | mzML reading, Java peak processing and alignment |
| [metir/results.py](metir/results.py) | ASCA+ workbook import, contrast deduplication and ion relationships |
| [metir/io.py](metir/io.py) | Polarity keys, schema handling, ranked candidates, MGF routing |
| [metir/raw.py](metir/raw.py), [metir/lcms.py](metir/lcms.py) | Local Thermo RAW conversion, feature extraction and alignment |
| [metir/metadata.py](metir/metadata.py), [metir/preprocess.py](metir/preprocess.py) | Sample identity, normalization, drift correction and feature audit |
| [metir/study_pca.py](metir/study_pca.py) | QC and subset PCA, order diagnostics and multiple testing |
| [metir/workspace.py](metir/workspace.py), [metir/workflow.py](metir/workflow.py) | Versioned studies and cancellable analyses |
| [metir/notebook.py](metir/notebook.py) | Passive notebook and MIME reading, text suggestions |
| [metir/design.py](metir/design.py) | Experimental design, exchangeability and term diagnostics |
| [metir/contrast.py](metir/contrast.py) | Adjusted two-group estimates with HC3 confidence intervals |
| [metir/stats.py](metir/stats.py) | ASCA+, permutation tests and exploratory statistics |
| [Windows display checks](docs/DISPLAY.md) | Desktop recovery and verification during prolonged sessions |
| [metir/dual.py](metir/dual.py) and [report](metir/dual_report.py) | Ion families, reciprocal cross-mode candidates, matched panels and illustrated French summaries |
| [metir/pathways.py](metir/pathways.py) and [panel definitions](metir/data/panels.tsv) | Local set comparisons, structure mapping, enrichment, correlation clustering and the Kohonen map |
| [metir/insights.py](metir/insights.py) and [metir/neural.py](metir/neural.py) | Adjusted effects, rank associations, enrichment and local neural models |
| [metir/reference.py](metir/reference.py) and [tools/build_chebi.py](tools/build_chebi.py) | Offline lookup, adduct scanning and reference generation |
| [metir/automatch.py](metir/automatch.py), [metir/catalogs.py](metir/catalogs.py) | Auto-match workflows and local reference libraries |
| [metir/open_world.py](metir/open_world.py), [metir/scissors.py](metir/scissors.py) | Open-world odds, its confidence and computed fragmentation |
| [metir/extended.py](metir/extended.py) | Download and index of the public GNPS2 collections |
| [metir/tables.py](metir/tables.py) | Spreadsheet and structured text readers |
| [metir/chem.py](metir/chem.py) | RDKit checks, reference hints and external queries |
| [metir/static](metir/static) | Charts, navigation and review state |
| [metir/server.py](metir/server.py) | Local APIs, job progress, packaged resources and download routes |

Activate the `metir` Conda environment or the project’s `.venv` and run the following commands from the repository root.

```sh
python -m pip install -e ".[test]" "pyinstaller>=6.15,<7" pillow
python -m pytest -q
python tools/build.py
python tools/notices.py
python tools/package_desktop.py
```

Run `python tools/check_dual.py`, `python tools/check_pathways.py`, `python tools/check_blocks.py`, `python tools/check_figures.py`, `python tools/check_discovery.py`, `python tools/check_open_world.py` and `python tools/check_tour.py --narrow` with Chromium installed to verify the interactive workflows using temporary study libraries. Set `METIR_CHROMIUM` to the browser executable if needed.

The [manual](docs/MANUAL.md) is also available offline through **Guide → Illustrated manual**. After editing it, install Python-Markdown with `python -m pip install markdown` and run `python tools/build_guide.py`. To refresh the GIFs, run `python tools/check_figures.py --shots build/guide` with a fresh directory, `python tools/check_blocks.py --shots build/guide`, `python tools/check_pathways.py --shots build/guide`, then `python tools/build_guide.py --shots build/guide` with FFmpeg installed. Run `python tools/record_tutorials.py` for the Auto-match and Open-world odds recordings. Use `python tools/build_logo.py` to record the animated README logo from the desktop SVG.

Plot and ZIP writers are bundled for offline use. To update the bundle, run `npm ci` and `node build.mjs` inside [tools/writers](tools/writers). See the [writer licenses](metir/static/writers-LICENSE.txt) and [DejaVu font license](metir/static/DejaVu-LICENSE.txt). Ordinary installs require no Node toolchain.

Build on the target operating system. Packaging requires Inno Setup 6 on Windows, the macOS command line tools on a Mac, or `dpkg-deb` on Ubuntu 24.04. PyInstaller writes to `dist/` and the installers go to `installers/`.

The [release workflow](.github/workflows/release.yml) runs the test suite, installs the packages and checks Doctor and the desktop on Windows x64, macOS 15 (Apple silicon and Intel) and Ubuntu 24.04. A manual run builds artifacts by default. To release a new version, update both Python version declarations and [release notes](docs/RELEASE.md), then run the workflow on `main` with **Publish** selected. A matching version tag also triggers publication. Every build must pass before GitHub receives the release and checksums. For changes to the Java sources, see the [engine rebuild instructions](docs/MZMINE.md#maintenance).

## Data handling

The desktop stores completed changes for real projects in `~/.metir/studies.sqlite3`. This includes imported sample information and previous revisions. Protect the file accordingly. A portable `.metir` contains the current snapshot and activity log. Version recovery uses the local database. A hosted preview processes imports on the preview computer and requires manual saving. Save the project in an approved location and open only trusted project files. Each base64-encoded table or notebook input must be below 85 MiB and the combined JSON request below 128 MiB. Large studies can require subsetting first. Raw transfers are binary and have separate [limits](docs/MZMINE.md). The service has no built-in authentication. Keep its default loopback binding outside a protected environment.

The offline scan and neural views run on the computer running METIR. Only an explicit online database query sends the entered search term to PubChem or KEGG. PubChem naming sends a full InChIKey. NPClassifier sends candidate SMILES. External websites receive their search terms when opened. You can skip all network features and review previously exported results offline.
