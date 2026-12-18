"""Independent encoders for known open spectra and aligned table examples."""

import base64
import gzip
import struct
import zlib
from io import BytesIO

import pytest

from metir import io, lcms, openmsio
from metir.server import dispatch


def binary(*numbers):
    return base64.b64encode(
        zlib.compress(struct.pack(">" + "f" * len(numbers), *numbers))
    ).decode()


def xml_data(i, height):
    return f'<scan msLevel="1" peaksCount="1" retentionTime="PT{60 + i}S" polarity="+" centroided="1"><peaks precision="32" compressionType="zlib">{binary(101, height)}</peaks></scan>'


def legacy(i, height):
    def array(tag, value):
        text = base64.b64encode(struct.pack("<d", value)).decode()
        return f'<{tag}><data precision="64" endian="little" length="1">{text}</data></{tag}>'

    return f"""<spectrum><spectrumDesc><spectrumSettings>
      <acqSpecification spectrumType="discrete"/>
      <spectrumInstrument msLevel="1">
      <cvParam accession="PSI:1000037" value="Positive"/>
      <cvParam accession="PSI:1000039" value="{60 + i}"/>
      </spectrumInstrument></spectrumSettings></spectrumDesc>
      {array("mzArrayBinary", 101)}{array("intenArrayBinary", height)}</spectrum>"""


@pytest.mark.parametrize(
    "ext,encode",
    [
        ("mzXML", xml_data),
        ("mzData", legacy),
        ("csv", lambda i, y: f"{60 + i},POS,101,{y}\n"),
        ("tsv", lambda i, y: f"{60 + i}\tPOS\t101\t{y}\n"),
    ],
)
def test_open_scans_reach_engine(ext, encode):
    scans = "".join(
        encode(i, y)
        for i, y in enumerate([0, 1050, 2400, 5000, 9700, 8500, 4100, 1050, 0])
    )
    text = (
        f'<run xmlns="urn:example">{scans}</run>'
        if ext.startswith("mz")
        else "rt_sec,polarity,mz,intensity\n".replace(
            ",", "\t" if ext == "tsv" else ","
        )
        + scans
    )
    stream = gzip.compress(text.encode())
    name = "A." + ext + ".gz"
    run = lcms.process(BytesIO(stream), name, "POS", lcms.Parameters())
    assert run["summary"]["scans"] == 9
    assert run["peaks"][0]["mz"] == 101
    assert run["peaks"][0]["rt"] == pytest.approx(64 / 60)
    with pytest.raises(ValueError, match="No NEG"):
        lcms.process(BytesIO(stream), name, "NEG", lcms.Parameters())


def test_nested_precursor_and_rejections():
    def read(data):
        return list(openmsio.mzxml(BytesIO(data.encode()), "POS", False))

    child = (
        xml_data(2, 450)
        .replace('msLevel="1"', 'msLevel="2"')
        .replace(
            "<peaks ", '<precursorMz precursorCharge="2">403.125</precursorMz><peaks '
        )
    )
    parent = xml_data(0, 2000).replace("</scan>", child + "</scan>")
    ms2, ms1 = read(parent)
    assert ms2[-2:] == (403.125, 2)
    assert ms1[-2:] == (None, None)
    with pytest.raises(ValueError, match="polarity"):
        read(parent.replace('polarity="+"', ""))
    with pytest.raises(ValueError, match="length|oversized"):
        read(parent.replace('peaksCount="1"', 'peaksCount="0"'))
    with pytest.raises(ValueError, match="ordered|increasing"):
        list(
            openmsio.centroid_table(
                BytesIO(b"rt_min,mz,intensity,polarity\n1,50,5,+\n1,40,9,+"), "POS", ","
            )
        )


def test_openms_imports_and_mztab():
    def read(file, contents):
        project = io.add(io.project(), "POS", "mzmine", file, contents.encode())
        return next(iter(project["features"].values()))

    row = read(
        "Q1.featureXML",
        '<featureMap><featureList><feature id="f_3"><position dim="0">120</position><position dim="1">105</position><intensity>1000</intensity></feature></featureList></featureMap>',
    )
    assert (row["rt"], row["areas"]) == (2, {"Q1": 1000})
    row = read(
        "test.consensusXML",
        '<consensusXML><mapList><map id="0" name="A.mzML"/><map id="1" name="B.mzML"/></mapList><consensusElementList><consensusElement id="e_1"><centroid rt="90" mz="200"/><groupedElementList><element map="1" it="321"/></groupedElementList></consensusElement></consensusElementList></consensusXML>',
    )
    assert row["areas"] == {"A.mzML": None, "B.mzML": 321} and row["rt"] == 1.5
    header = "SFH\tSMF_ID\texp_mass_to_charge\tretention_time_in_seconds\tcharge\tabundance_assay[1]\n"
    row = read("run.mztab", header + "SMF\t3\t200\t60\t1\t120")
    assert row["rt"] == 1 and row["areas"] == {"assay[1]": 120}
    with pytest.raises(ValueError, match="polarities"):
        read("run.mztab", header + "SMF\t3\t200\t60\t-1\t120")


def test_explicit_mapping():
    content = b"Class\t\t\tA\nAlignment ID\tAverage Mz\tAverage Rt(min)\tBlank\tMouse\tp\n3\t121\t120\t25\t56\t0.9\n"
    preview = dispatch(
        "/api/area-preview", {"name": "msdial.txt", "bytes": base64.b64encode(content)}
    )
    assert preview["count"] == 1
    spec = {
        "id": "Alignment ID",
        "mz": "Average Mz",
        "rt": "Average Rt(min)",
        "unit": "s",
        "samples": ["Mouse"],
    }
    p = io.add(io.project(), "NEG", "mzmine", "msdial.txt", content, mapping=spec)
    assert p["features"]["NEG/3"]["areas"] == {"Mouse": 56}
    assert p["features"]["NEG/3"]["rt"] == 2
    with pytest.raises(ValueError, match="distinct"):
        io.add(
            io.project(),
            "NEG",
            "mzmine",
            "msdial.txt",
            content,
            mapping={**spec, "samples": ["Average Mz"]},
        )


@pytest.mark.parametrize(
    "ext,data",
    [
        ("mgf", "BEGIN IONS\nTITLE=Test\n120 9\n80 4\nEND IONS"),
        ("msp", 'Name: Test\nNum Peaks: 2\n120 9 "A"; 80 4 "B"'),
        ("ms2", "H\tCreationDate\t-\nS\t3\t3\t250\nZ\t1\t250\n120 9\n80 4"),
        ("dta", "250 1\n120 9\n80 4"),
        ("csv", "m/z,intensity\n120,9\n80,4"),
        ("tsv", "120\t9\n80\t4"),
    ],
)
def test_libraries(ext, data):
    r = openmsio.library("file." + ext, data.encode())
    assert r[0]["peaks"] == [[80, 4], [120, 9]]


def test_bad_library():
    with pytest.raises(ValueError, match="Num Peaks"):
        openmsio.library("bad.msp", b"Name: Bad\nNum Peaks: 2\n123 10")
    with pytest.raises(ValueError, match="Missing END"):
        openmsio.library("bad.mgf", b"BEGIN IONS\n23 4")


def test_netcdf_andi(tmp_path):
    from scipy.io import netcdf_file

    path = tmp_path / "example.cdf"
    with netcdf_file(path, "w") as file:
        file.experiment_type = "Centroided Mass Spectrum"
        file.test_ionization_polarity = "Positive"
        file.createDimension("scan", 9)
        for key, values in {
            "scan_acquisition_time": list(range(60, 69)),
            "mass_values": [101] * 9,
            "scan_index": list(range(9)),
            "point_count": [1] * 9,
            "intensity_values": [0, 1050, 2400, 5000, 9700, 8500, 4100, 1050, 0],
        }.items():
            file.createVariable(key, "i", ("scan",))[:] = values
    data = path.read_bytes()

    def run(mode="POS", **settings):
        return lcms.process(
            BytesIO(data), path.name, mode, lcms.Parameters.parse(settings)
        )

    with pytest.raises(ValueError, match="Confirm"):
        run()
    with pytest.raises(ValueError, match="polarity"):
        run("NEG", cdf_confirm=True)
    with pytest.raises(ValueError, match="scan type"):
        run(cdf_confirm=True, cdf_profile=True)
    assert run(cdf_confirm=True)["peaks"][0]["rt"] == pytest.approx(64 / 60)


def test_xcms_blank_rowname_header():
    content = b'"","mzmed","rtmed","sample A"\n"FT100",250,120,4000\n'
    table = openmsio.vendor_rows("r.csv", content)
    assert table["rows"][0]["feature_id"] == "FT100"
