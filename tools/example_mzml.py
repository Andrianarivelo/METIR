"""Generate two tiny, synthetic LC-MS parser fixtures, with a known RT shift.

They are intentionally minimal test streams, not vendor files or calibrants.
The same streams are served by the self-contained in-app walkthrough.
"""

from pathlib import Path
import math
import base64
import struct
import zlib


def cv(code, value="", extra=""):
    return f'<cvParam accession="MS:{code}" value="{value}" {extra}/>'


def array(code, values, compress):
    raw = struct.pack("<" + ("d" if code == 1000514 else "f") * len(values), *values)
    payload = base64.b64encode(zlib.compress(raw) if compress else raw).decode()
    return f"<binaryDataArray>{cv(code)}{cv(1000523 if code == 1000514 else 1000521)}{cv(1000574 if compress else 1000576)}<binary>{payload}</binary></binaryDataArray>"


def spectrum(index, rt, mz, y, precursor=None, compressed=True):
    time = cv(1000016, rt, 'unitAccession="UO:0000010"')
    parent = (
        f"<precursorList><precursor><selectedIonList><selectedIon>{cv(1000744, precursor)}{cv(1000041, 1)}</selectedIon></selectedIonList></precursor></precursorList>"
        if precursor
        else ""
    )
    return f'<spectrum id="scan={index}" defaultArrayLength="{len(mz)}">{cv(1000511, 2 if precursor else 1)}{cv(1000130)}{cv(1000127)}<scanList><scan>{time}</scan></scanList>{parent}<binaryDataArrayList>{array(1000514, mz, compressed)}{array(1000515, y, compressed)}</binaryDataArrayList></spectrum>'


def simulated(second=False):
    scans = []
    for i in range(41):
        shift = 1 if second else 0

        def peak(center, height):
            return height * math.exp(-0.5 * ((i - center - shift) / 2.3) ** 2)

        masses = [150.123 + shift * 0.0003, 237.172 + shift * 0.0004, 392.21, 600.02]
        values = [
            peak(11, 34000 if second else 48000),
            peak(18, 90000 if second else 56000),
            peak(29, 17000 if not second else 0),
            200,
        ]
        scans.append(
            spectrum(len(scans) + 1, 60 + i, masses, values, compressed=not second)
        )
        if i == 18 + shift:
            scans.append(
                spectrum(
                    len(scans) + 1,
                    60 + i + 0.12,
                    [45, 78, 98, 143, 156, 196, 220],
                    [720, 422, 132, 1900, 312, 1204, 96],
                    masses[1],
                )
            )
    return (
        '<mzML xmlns="http://psi.hupo.org/ms/mzml"><run><spectrumList count="'
        + str(len(scans))
        + '">\n'
        + "\n".join(scans)
        + "</spectrumList></run></mzML>"
    )


if __name__ == "__main__":
    folder = Path(__file__).resolve().parents[1] / "metir" / "static"
    for i in (0, 1):
        (folder / f"synthetic-{i + 1}.mzML").write_text(
            simulated(bool(i)), encoding="utf-8"
        )
