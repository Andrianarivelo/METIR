## Install METIR Studio 0.7.0

Choose one file from **Assets** below. Each desktop build includes Python, Java, the embedded mzmine modules and 33,352 offline ChEBI records.

| Computer | Download | Open METIR |
| --- | --- | --- |
| Windows x64 | `METIR-Windows-x64-Setup.exe` | Run Setup and select **METIR Studio** in Start. No administrator account is required. |
| Mac with Apple silicon | `METIR-macOS-arm64.dmg` | Open the image, drag **METIR** into **Applications**, then eject the image. |
| Mac with Intel processor | `METIR-macOS-x86_64.dmg` | Use the same drag-and-drop installation. Check **About This Mac** to find your processor. |
| Ubuntu 24.04 x86-64 | `METIR-Linux-amd64.deb` | Open with the software installer or run `sudo apt install ./METIR-Linux-amd64.deb`. |
| Linux x86-64 with compatible desktop libraries and glibc 2.39+ | `METIR-Linux-x86_64.tar.gz` | Extract the whole folder and launch `./METIR/METIR`. |

Windows Setup has no publisher signature. The Mac app uses an ad hoc signature and has no Apple notarization. If your system blocks a build, use the [Conda installer](https://github.com/Andrianarivelo/METIR#install-with-conda). Compare downloads with **SHA256SUMS**. Thermo RAW conversion requires a separate converter.

## New: Auto-match with Open-world odds

**Auto-match** is new in the installers. It compares your ions with local databases and reference spectra, ranks the candidates and pins well-supported names. You choose one of four workflows. **Open-world odds** is the newest. It states one confidence per ion, and "none of these" is always a possible answer.

- It compares your MS² spectrum with measured reference spectra.
- **Virtual scissors** cut each candidate structure and check whether the pieces explain the fragments. This also works for a compound without a reference spectrum.
- Names are pinned from 85% confidence. You can raise this limit.
- An optional **Extended MS²** library adds about 570,000 public spectra. You download it once (2.3 GB) and then use it offline.

![Open-world odds in a synthetic example](https://raw.githubusercontent.com/Andrianarivelo/METIR/v0.7.0/metir/static/guide-odds.gif)

We asked 4,476 public spectra. The databases listed the true structure for about 2,700 of them. These were asked a second time with that structure removed. Every pin in that round counts as an error. Both workflows had the same reference spectra.

| Workflow and library | Right pins | Errors | Precision |
| --- | ---: | ---: | ---: |
| Evidence tiers, GNPS | 148 | 34 | 81% |
| **Open-world odds, GNPS** | **336** | 36 | **90%** |
| Evidence tiers, extended library | 406 | 76 | 84% |
| **Open-world odds, extended library** | **687** | 75 | **90%** |

Right means the correct atom connections, not the stereochemistry. Most ions stay unpinned: the odds pinned the right name for 12% of the answerable spectra with GNPS and 25% with the extended library. Evidence tiers received the extended spectra only for this comparison. In METIR only Open-world odds reads that library.

**Limits.** Part of the gain comes from naming compounds with an open stereoisomer. With the extended library the stated confidence was about 3 points too high, and it was much too high for rare compounds. Precursor masses and isotope signals were simulated. The older workflows ran without MS2Query and SIRIUS. All test spectra came from pure compounds. [Read the full test](https://github.com/Andrianarivelo/METIR/blob/v0.7.0/docs/ANNOTATION_VALIDATION.md#open-world-odds).

## Also new since 0.5.0

- **Study manager** keeps local studies and recent files in one window. Link a study to a file, turn on auto-save and resume completed comparisons, figure boards and searches.
- **Doctor and setup** checks the installation and installs missing databases and tools.
- **ASCA+ → Match significant** searches names only for the features that pass your effect. ASCA+ now accepts up to five factors, covariates and tables with missing peaks.
- The **SIRIUS** page links RAW, mzML or MGF spectra to an existing peak table.
- Database downloads now also work on Macs without Python. Earlier versions could not find the certificates they need.
- **File** and **View** menus, page help for every tool and animated walkthroughs.

**Combined evidence** is the default Auto-match workflow. Choose Open-world odds in the settings. If you used 0.6.0 from source, your studies keep their workflow.

## Try it

1. Link your MS² spectra on the **SIRIUS** page with **Link RAW or mzML** or **Attach MGF**. Runs processed on the **MZmine** page already include them. The built-in demo has no MS² spectra, so its ions stay **Not judged**.
2. Go to **Search → Settings** and choose **Open-world odds** under **Identification workflow**.
3. Under **Reference libraries**, choose **Download GNPS2 collections**. Save the settings.
4. Run **Auto-match**. Select an ion and read **What the odds rest on**.

[Illustrated guide](https://github.com/Andrianarivelo/METIR/blob/v0.7.0/docs/MANUAL.md#ask-for-one-confidence-per-ion) · [Tutoriel en français](https://github.com/Andrianarivelo/METIR/blob/v0.7.0/docs/TUTORIEL-FR.md#demander-une-seule-probabilité-par-ion) · [How it decides](https://github.com/Andrianarivelo/METIR/blob/v0.7.0/docs/AUTO_MATCH.md#open-world-odds) · [All changes](https://github.com/Andrianarivelo/METIR/blob/v0.7.0/CHANGELOG.md)

Save a copy of important projects before upgrading. A pin is a putative annotation. Confirm important results with an authentic standard.
