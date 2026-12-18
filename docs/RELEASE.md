## Install METIR Studio 0.4.0

Choose one file from **Assets** below. Each desktop build includes Python, Java, the embedded mzmine modules and 33,352 offline ChEBI records.

| Computer | Download | Open METIR |
| --- | --- | --- |
| Windows x64 | `METIR-Windows-x64-Setup.exe` | Run Setup and select **METIR Studio** in Start. No administrator account is required. |
| Mac with Apple silicon | `METIR-macOS-arm64.dmg` | Open the image, drag **METIR** into **Applications**, then eject the image. |
| Mac with Intel processor | `METIR-macOS-x86_64.dmg` | Use the same drag-and-drop installation. Check **About This Mac** to find your processor. |
| Ubuntu 24.04 x86-64 | `METIR-Linux-amd64.deb` | Open with the software installer or run `sudo apt install ./METIR-Linux-amd64.deb`. |
| Linux x86-64 with compatible desktop libraries and glibc 2.39+ | `METIR-Linux-x86_64.tar.gz` | Extract the whole folder and launch `./METIR/METIR`. |

Windows Setup has no publisher signature. The Mac app uses an ad hoc signature and has no Apple notarization. If your system blocks a build, use the [Conda installer](https://github.com/Andrianarivelo/METIR#install-with-conda). Compare downloads with **SHA256SUMS**. Thermo RAW conversion requires a separate converter.

## New in 0.4.0

- **Pathways** compares 24 focused metabolite panels, your KEGG or feature GMT sets, molecular blocks, Spearman clusters and a small self-organizing neural map.
- Use Welch, paired or Kruskal–Wallis tests. Inspect confidence intervals, group heatmaps, individual measurements, membership overlap, overrepresentation and the influence of single members.
- Trace exact key mappings and duplicate ions. Save interesting sets for review under Blocks. Export PDF, SVG, PNG and CSV.
- Faster wide-matrix ASCA+ and PCA, progress indicators, an animated logo and a 20-step tour. The [manual](https://github.com/Andrianarivelo/METIR/blob/v0.4.0/docs/MANUAL.md#compare-pathways-and-learned-groups) includes 13 animated tutorials.

## Try it in the demo

1. Open **Pathways** in POS mode. Choose **Compare sets** using the default Diet comparison.
2. Inspect **Aromatic amino acids**. Look for opposite shifts in the member table and read the omission check before interpreting the mean.
3. Choose **Neural map** to explore co-varying ions without structure assignments. Reproduce the pattern in independent samples before interpreting a learned group.
4. Review the mapping CSV, original areas, spectra and study design. The built-in panels are selected candidates. Abundance differences alone cannot establish pathway activation.

[Walkthrough](https://github.com/Andrianarivelo/METIR#try-the-new-tools) · [Tutoriel en français](https://github.com/Andrianarivelo/METIR/blob/main/docs/TUTORIEL-FR.md) · [Methods and limitations](https://github.com/Andrianarivelo/METIR/blob/main/docs/METHODS.md)

The automated checks exercise software using simulated data. They do not establish biological or clinical validity. Export a copy of important projects before upgrading.
