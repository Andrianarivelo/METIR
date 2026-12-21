# Windows display and recovery

METIR uses software compositing by default on Windows to reduce flashes of the
sheet behind a dialog. This setting leaves GPU canvas and raster support
available. To compare the system default or open the same local application
in a browser, close the current window after saving and run one of these
commands from the project directory.

```powershell
python run_metir.py --compositing auto
python run_metir.py --browser
```

The idle header is static. Progress indicators still move during work. The
metadata link dialog uses an opaque backdrop so that thousands of editable
cells do not need to be painted beneath it. The match count is ready when the
dialog opens. Rechecking an unchanged workbook keeps the grid, scroll position
and saved results in place.

If the WebEngine renderer terminates, the desktop window shows a native
recovery screen. Choose **Restart the display**, then open the last saved
revision from **Projects**. Unsaved changes may have been lost. METIR waits
for an explicit restart and does not automatically retry an analysis. If
restarting fails, close and reopen METIR.

## Reproduce the desktop checks

Run the following checks from a Windows source checkout with the METIR
environment active. The recovery check needs no input files.

```powershell
python tools/check_desktop_recovery.py
```

This opens the real Qt window off screen. It calls the renderer termination
handler with a simulated crash status, checks the warning and a single
user-initiated reload, then checks that closing waits for a simulated pending
write. It leaves running processes alone. The Windows launcher tests run this
check as a subprocess.

For a longer check, supply a portable project with a populated sample grid
and a matching workbook that enables the sample join button without manual
mapping. Replace the two example paths and choose fresh output names on each
run. The first run reapplies the workbook about every ten seconds. The
second keeps the same dialog open throughout.

```powershell
$study = 'C:\studies\example.metir'
$metadata = 'C:\studies\metadata.xlsx'
python tools/check_desktop_soak.py --study $study --metadata $metadata --seconds 600 --output outputs/Display-soak/repeat.csv
python tools/check_desktop_soak.py --study $study --metadata $metadata --seconds 600 --hold --output outputs/Display-soak/hold.csv
```

Both runs use a temporary project library on loopback. The source files are
read only. Qt receives local hover events during half of each ten-second
interval without moving the system pointer or taking focus. To compare
compositors, add `--compositing auto`. To vary sampling, use
`--interval-ms` (default 200). Keep scale, project, interval and duration
fixed for comparisons.

## Interpret the logs

* The chosen CSV records time since the first sampled frame, dialog cycle,
  grid input count, JavaScript round trip, gap between samples, button color
  coverage, central image brightness, renderer ID and Windows private memory.
  Logs omit screenshots and cell contents.
* The adjacent `.events.csv` records calls from startup onward, including
  dialog transitions, timer gaps and asynchronous Qt paint events outside
  forced captures. A long gap between sampled frames can include an
  intentional workbook application. Inspect the phase before attributing a
  gap to an unresponsive renderer.
* Sampling begins after the enabled dialog has had 600 ms to settle.
  Coverage below 30% of the button area in its expected mint color fails
  the run. The test continues to distinguish late first paints from later
  disappearance. A palette change requires rechecking this threshold.
  Missing controls, a lost grid, a changed renderer, or 30 seconds without
  an eligible frame also fail the check. A successful run exits with code 0.
* Off-screen grabs test Qt's rendered surface. They cannot establish what
  a monitor showed between samples, or rule out desktop compositor, driver,
  scaling or multi-monitor problems. Private memory includes caches and
  instrumentation overhead. A rising trajectory warrants investigation and
  alone cannot establish a leak.
