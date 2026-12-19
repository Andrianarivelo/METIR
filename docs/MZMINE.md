# Embedded mzmine processing

METIR runs selected [mzmine-community 4.11.15](https://github.com/mzmine/mzmine/tree/v4.11.15/mzmine-community) Java methods directly in the desktop app using JPype and a Python-packaged Java 21 runtime. Analysis runs locally without a separate mzmine installation or account. The [MIT notice](../metir/mzmine/LICENSE.txt) ships with the source and inside the compiled jar. Thermo RAW input uses an additional local converter.

## Two ways to start

**Revisit an existing analysis.** Choose **Pipeline → Import MZmine table**. Supply the original aligned table as CSV or TSV. The row ID, m/z, retention time in minutes and per-injection peak areas allow METIR to review recorded results while preserving the original row numbers. Load related notebook and ASCA+ results under the same polarity. Mixing alignments can silently associate different ions.

**Process new injections.** Enter a project name, choose the polarity, then select **Pipeline → Process injections**. Select the corresponding injections acquired with the same method. Each filename must be unique. For a switching acquisition, only the selected polarity enters the alignment. Repeat for the other polarity if needed. A batch produces new row IDs ordered by retention time and m/z. Record these IDs in downstream analyses.

To try the procedure without using study data, open **MZmine → Try two simulated runs** from the demo. The two tiny mzML streams contain a one-second shift. Expect three rows, one missing area and one row with a representative MS² spectrum.

![Recorded LC-MS run with simulated injections](lcms.gif)

1. Select Thermo RAW files or uncompressed or gzip-compressed mzML. Supported mzML arrays are little-endian 32 or 64 bit IEEE floats, uncompressed or zlib-compressed. Label spectra as centroid or profile with explicit polarity, MS level and scan time. Convert other vendor formats first, retaining precursor and scan metadata. Separate mobility or multiple same-time channels before import.
2. Choose noise and apex thresholds based on blanks and pooled QC. The default numbers illustrate operation. Tune the minimum number of consecutive scans to the actual chromatographic width and duty cycle. For the mass window, the larger of the absolute and ppm tolerances applies. The minimum search radius, maximum duration and RT alignment tolerance use minutes. The quantile controls chromatographic background removal. The apex/edge ratio compares maximum intensity with each boundary. Presence is the minimum percentage of injections with an observed peak.
3. Inspect the MS¹ total ion current per file and the number of resolved peaks. The TIC overview keeps maxima within time bins. Selecting a feature shows its resolved chromatogram from the run with the highest apex. The fragment panel uses the highest total fragment intensity among matched DDA scans. It may come from a different run. Only unambiguous single-precursor candidates within the RT boundaries and configured precursor ppm are paired. Chimeric signals still require manual review.
4. Inspect **Feature presence** to see how many aligned rows passed the threshold. The desktop starts at 50%. For rare, group-specific or strongly diluted signals, choose a threshold appropriate to the design, or 0% to retain every row. **QC CSV** records counts, settings and timings. **Areas CSV** exports retained peak areas with missing observations left blank. Each chart offers SVG, PNG and PDF.
5. Choose **Next · Metadata**. The sheet starts from the original filenames. Match experimental factors, QC dilutions and injection order before [preprocessing](PREPROCESSING.md). Use acquisition records for order, since neither the sheet's sort order nor file completion order establishes when injections occurred. The local project stores the completed alignment and parameters. Save a portable copy for backup.
6. **All MS² · MGF** exports one representative observed spectrum per matched row. For a smaller list, open the row via its ID, mark **Select for MS²**, then choose **SIRIUS → Selected MS²**. No spectra are invented for ions lacking MS². Use the same feature IDs when importing SIRIUS candidates.

## Additional open formats on main

The embedded engine accepts [additional scan formats](MANUAL.md#scan-formats) including mzXML with scan polarity, mzData, classic ANDI-MS and long MS¹ centroid tables. [OpenMS features and mzTab-M](MANUAL.md#import-an-alignment) preserve the existing alignment. Use the [standalone spectrum viewer](MANUAL.md#inspect-spectra) for MGF, MSP, MS2, DTA and two-column peak lists.

## Thermo RAW setup

The desktop detects the local [CompOmics ThermoRawFileParser release](https://github.com/CompOmics/ThermoRawFileParser/releases/tag/v.2.0.0-dev) when you choose a `.raw` file. If absent, the setup dialog offers an optional download for x64 Windows, Linux and macOS, plus Apple silicon. This is the upstream public test release. Review its [Apache license](https://github.com/CompOmics/ThermoRawFileParser/blob/v.2.0.0-dev/LICENSE) and the separate [Thermo RawFileReader terms](https://github.com/CompOmics/ThermoRawFileParser/blob/v.2.0.0-dev/THERMO_LICENSE). The converter and vendor libraries are distributed separately by their publishers.

The download sends no study information to GitHub. METIR verifies the published SHA-256 digest and size before extracting the self-contained build into `~/.metir/tools/ThermoRawFileParser-v.2.0.0-dev`. For an existing installation, set `METIR_THERMO_PARSER` to an absolute path to the executable before starting METIR. Record its version independently. An installed converter operates offline.

The app copies each uploaded injection into an isolated temporary directory, validates the Finnigan signature, and streams plain mzML directly from the converter. The original filename remains the sample key. **Vendor centroids** uses native peak picking. **As recorded** disables vendor peak picking, allowing the embedded detector to process profile spectra when available. This choice can change areas, peak counts and row IDs. **MS¹ areas only** skips fragment matching and restricts RAW conversion to MS¹. Choose it for an expedited area table, or when the acquisition is unsuitable for DDA matching.

## Implementation and scope

| Stage | Source and changes |
| --- | --- |
| Mass detection | [CentroidMassDetector](https://github.com/mzmine/mzmine/blob/v4.11.15/mzmine-community/src/main/java/io/github/mzmine/modules/dataprocessing/featdet_massdetection/centroid/CentroidMassDetector.java) retains points at or above the floor. [ExactMassDetector](https://github.com/mzmine/mzmine/blob/v4.11.15/mzmine-community/src/main/java/io/github/mzmine/modules/dataprocessing/featdet_massdetection/exactmass/ExactMassDetector.java) applies FWHM interpolation to profile data. The Java methods in [Detectors.java](../metir/mzmine/Detectors.java) use local array adapters. Negative signals are clipped to zero. |
| Chromatogram building | [ModularADAPChromatogramBuilderTask and ADAPChromatogram](https://github.com/mzmine/mzmine/tree/v4.11.15/mzmine-community/src/main/java/io/github/mzmine/modules/dataprocessing/featdet_adapchromatogrambuilder) adapted in [Engine.java](../metir/mzmine/Engine.java). Stable priority sort of apex-eligible points and a scan-order replay, nonoverlapping half-open mass windows, strongest point per scan, continuous scan filter. METIR uses a TreeMap and a dense time interval with zero values for missing scans. |
| Peak resolution | [MinimumSearchFeatureResolver](https://github.com/mzmine/mzmine/blob/v4.11.15/mzmine-community/src/main/java/io/github/mzmine/modules/dataprocessing/featdet_chromatogramdeconvolution/minimumsearch/MinimumSearchFeatureResolver.java) Java search, shape and endpoint methods with small local adapters. The minimum relative height is fixed at zero. Areas use trapezoids in intensity × seconds, m/z uses intensity weighting. |
| Alignment and MS² | [METIR Python implementation](../metir/lcms.py) uses the [mzmine centre score](https://github.com/mzmine/mzmine/blob/v4.11.15/mzmine-community/src/main/java/io/github/mzmine/util/RangeUtils.java) on m/z and RT. Largest peak list first, equal weights, greedy one-to-one matching, mean coordinates updated per file. The DDA selection, TIC reduction, CSV and MGF writers belong to METIR. |

The supported subset covers LC-MS with MS¹ and optional narrow-window DDA. Full wizard projects, DIA deconvolution, ion mobility, Numpress, gap filling, nonlinear RT warping and SIRIUS computation remain outside this engine. For MS¹-only work, use the aligned areas. The ion links in Evidence and adduct or isotope groups in [Combine](MANUAL.md#combine-rpos-and-rneg) are hypotheses. Full mzmine may produce different peak boundaries, row IDs and counts. Check standards, detection in blanks, pooled QC reproducibility, mass accuracy and carryover before interpreting real data. The software tests do not establish analytical equivalence.

The desktop server accepts binary uploads up to 8 GiB per injection, with temporary spooling above 16 MiB for mzML. It processes up to two injections together and aligns deterministically regardless of completion order. Select **One at a time** to reduce memory use. Available RAM, temporary disk space and JVM heap constrain practical sizes. In-memory scan arrays retain signals above noise. Only potential apexes enter the priority sort. The progress bar assigns one unit per injection and one for final alignment. It reports transfer, detection, resolution and alignment milestones. Cancellation takes effect at the next processing checkpoint. An incomplete batch leaves the previous study unchanged.

The server discards intermediate runs on completion, cancellation or idle expiration. The project keeps areas, representative traces, selected spectra, parameters and per-file QC statistics. Preserve the original raw data separately. Start with a small representative subset before running a full acquisition series.

## Maintenance

The package includes the reproducible compiled classes in `metir/mzmine/engine.jar`. After changing Java sources run `python tools/compile_mzmine.py` with a JDK 21 compiler, then `python -m pytest -q` and `python run_metir.py --doctor`. The two illustrative streams are generated by `tools/example_mzml.py`. Tests exercise numerical boundaries, FWHM, doublets, split peaks, seconds-to-minutes conversion, zlib and gzip, wrong polarity, DDA pairing and missing values. For independent manual smoke testing, try the [two public workshop QC files at the upstream tag](https://github.com/mzmine/mzmine/tree/v4.11.15/mzmine-community/src/test/resources/rawdatafiles/integration_tests/workshop_dataset) in POS.

## Performance and retention time correction

The default alignment keeps measured times. For repeated injections on the same LC method, enable **RT alignment → Correct stable drift** if standards suggest a constant shift. The largest peak list sets the initial reference. For each additional run the algorithm looks for reciprocal one-to-one mass matches within three RT windows. It subtracts the median time difference only when all checks pass.

- At least eight landmarks are available.
- They cover at least one minute and at least half the injection's observed peak span.
- Their median absolute deviation is at most one third of the RT tolerance. No corrected peak time can be negative.

Check the applied shift, landmark count, residual spread and fallback status in **Injection QC** CSV. Aligned row times change. Original scan times, extracted traces and fragment assignments stay unchanged. For nonlinear drift, verify the chromatography and align externally. The RNEG offset in **Combine** is a separate, user-supplied correction between two methods.

### Measured timings

[The benchmark](../tools/bench_lcms.py) uses a fixed random seed and includes output checksums. These are local Linux medians over seven timed iterations after one warm-up, Python 3.12 and the supplied Java 21 runtime. The baseline is the embedded METIR engine at `b0a7bdd`. Timings exclude file download, JVM startup, GUI drawing and serialization. Each row measures a separate workload. The standalone mzmine desktop application was not benchmarked.

| Workload | Previous | Updated | Speedup |
| --- | ---: | ---: | ---: |
| Public QC04 + QC05, in-memory mzML through assembled study | 593 ms | 400 ms | 1.49× |
| Synthetic ADAP and resolution, 720,000 observations | 424 ms | 98 ms | 4.35× |
| Synthetic alignment, 40 injections × 3,000 peaks | 219 ms | 90 ms | 2.44× |
| Synthetic ion relationships, 4,000 features × 120 samples | 563 ms | 215 ms | 2.62× |

The four output checksums matched with default alignment. The public pair returned 4,777 aligned rows, including 2,104 detected in both injections. The optimized reader streams spectrum metadata and arrays. The builder sorts only points eligible to begin a mass window, then replays scans in acquisition order. Alignment scores only competing matches. Ion review ranks groups of equal-length paired profiles together, keeping each pair's own missingness.

To reproduce, install the source in a development environment, obtain `QC04.mzML` and `QC05.mzML` from the public workshop dataset linked above and run `python tools/bench_lcms.py --repeats 7 QC04.mzML QC05.mzML`. Omit the filenames for synthetic cases alone. To compare revisions, run the same script against each checkout with its own `metir` package and JAR on the Python path. CPU load, acquisition density and file format affect speed. Matching these examples does not establish analytical equivalence on a new instrument.
