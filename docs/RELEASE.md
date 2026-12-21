## Install METIR Studio 0.5.0

Choose one file from **Assets** below. Each desktop build includes Python, Java, the embedded mzmine modules and 33,352 offline ChEBI records.

| Computer | Download | Open METIR |
| --- | --- | --- |
| Windows x64 | `METIR-Windows-x64-Setup.exe` | Run Setup and select **METIR Studio** in Start. No administrator account is required. |
| Mac with Apple silicon | `METIR-macOS-arm64.dmg` | Open the image, drag **METIR** into **Applications**, then eject the image. |
| Mac with Intel processor | `METIR-macOS-x86_64.dmg` | Use the same drag-and-drop installation. Check **About This Mac** to find your processor. |
| Ubuntu 24.04 x86-64 | `METIR-Linux-amd64.deb` | Open with the software installer or run `sudo apt install ./METIR-Linux-amd64.deb`. |
| Linux x86-64 with compatible desktop libraries and glibc 2.39+ | `METIR-Linux-x86_64.tar.gz` | Extract the whole folder and launch `./METIR/METIR`. |

Windows Setup has no publisher signature. The Mac app uses an ad hoc signature and has no Apple notarization. If your system blocks a build, use the [Conda installer](https://github.com/Andrianarivelo/METIR#install-with-conda). Compare downloads with **SHA256SUMS**. Thermo RAW conversion requires a separate converter.

## New in 0.5.0

- **Combine** brings RPOS and RNEG into one study. Open two projects as a new copy or work with two modes already in one project. Both sets of original measurements remain available.
- **Ion families** groups candidate adducts and carbon-13 isotopes. Inspect the evidence for each match, including ambiguous pairs and conflicting annotations.
- **Changes** compares the same saved ASCA+ contrast across modes. **Pathways** compares scores on the same eligible compounds, with 95% confidence intervals and separate multiple-testing corrections.
- Save an illustrated **French interpretation report** as offline HTML. Open it in a browser to print a PDF. Selected notebook figures and notes are optional.
- The [embedded LC-MS workflow](https://github.com/Andrianarivelo/METIR/blob/v0.5.0/docs/MZMINE.md#performance-and-retention-time-correction) speeds up peak detection, alignment and ion review. Optional drift correction keeps original scan times intact.

## Try it in the demo

1. Open **Combine** and choose **Try simulated ion families and shared pathways**.
2. Open **Grouping audit** to trace the sodium adduct and two isotopes back to POS/1042.
3. Choose **Pathways → Aromatic amino acids** to see which candidates contributed to the scores. Compare the effects in both modes.
4. Save **French report · HTML** or export the CSV tables for review.

[Illustrated guide](https://github.com/Andrianarivelo/METIR/blob/v0.5.0/docs/MANUAL.md#combine-rpos-and-rneg) · [Tutoriel en français](https://github.com/Andrianarivelo/METIR/blob/v0.5.0/docs/TUTORIEL-FR.md#combiner-rpos-et-rneg) · [Methods](https://github.com/Andrianarivelo/METIR/blob/v0.5.0/docs/METHODS.md)

Save a copy of important projects before upgrading. The automated checks use simulated data. Candidate matches require experimental confirmation, and agreement across polarities on the same specimens does not establish independent replication.
