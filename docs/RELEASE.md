## Install METIR Studio 0.3.0

Choose one file from **Assets** below. Each desktop build includes Python, Java, the embedded mzmine modules and 33,352 offline ChEBI records.

| Computer | Download | Open METIR |
| --- | --- | --- |
| Windows x64 | `METIR-Windows-x64-Setup.exe` | Run Setup and select **METIR Studio** in Start. No administrator account is required. |
| Mac with Apple silicon | `METIR-macOS-arm64.dmg` | Open the image, drag **METIR** into **Applications**, then eject the image. |
| Mac with Intel processor | `METIR-macOS-x86_64.dmg` | Use the same drag-and-drop installation. Check **About This Mac** to find your processor. |
| Ubuntu 24.04 x86-64 | `METIR-Linux-amd64.deb` | Open with the software installer or run `sudo apt install ./METIR-Linux-amd64.deb`. |
| Linux x86-64 with compatible desktop libraries and glibc 2.39+ | `METIR-Linux-x86_64.tar.gz` | Extract the whole folder and launch `./METIR/METIR`. |

Windows Setup has no publisher signature. The Mac app uses an ad hoc signature and has no Apple notarization. If your system blocks a build, use the [Conda installer](https://github.com/Andrianarivelo/METIR#install-with-conda). Compare downloads with **SHA256SUMS**. Thermo RAW conversion requires a separate converter.

## New in 0.3.0

- **Molecular blocks** combine chemical families and custom feature lists. Read detection, change, significance and your biological review separately. Explore ranked changes, block PCA and individual measurements.
- **Style** customizes plots and builds multi-panel figures. Download vector PDF, SVG, PNG and a CSV for each panel together in a ZIP file.
- Import mzXML, mzData, classic ANDI-MS, long MS¹ tables, OpenMS and mzTab-M features. Map custom columns and compare single or mirrored spectra.
- The [illustrated manual](https://github.com/Andrianarivelo/METIR/blob/v0.3.0/docs/MANUAL.md) has 12 animated tutorials and works offline under **Guide**.

## Try it in the demo

1. Open **Search** and run the offline scan. Inspect the mass error and adduct for L-tryptophan. A mass match is a hypothesis.
2. Open **Insights** to explore differences across the 158 positive-mode features, check sample quality and examine exploratory neural models.
3. Select **Blocks → Amino acids**. Compare the five significant features with the full block of 13. Use **Edit blocks** to save your own grouping and reason.
4. Choose **Tour** for help with editing metadata, processing mzML files, evaluating ASCA+ effects and saving your work.

[Walkthrough](https://github.com/Andrianarivelo/METIR#try-the-new-tools) · [Tutoriel en français](https://github.com/Andrianarivelo/METIR/blob/main/docs/TUTORIEL-FR.md) · [Methods and limitations](https://github.com/Andrianarivelo/METIR/blob/main/docs/METHODS.md)

The automated checks exercise software using simulated data. They do not establish biological or clinical validity. Export a copy of important projects before upgrading.
