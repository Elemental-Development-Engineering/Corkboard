"""Build-stage check of actual installed package bytes, including frontend assets."""

from pathlib import Path
from zipfile import ZipFile
import sysconfig

site = Path(sysconfig.get_path("purelib"))
for directory, package in [("vendor", "joinery"), ("/app", "corkboard")]:
    (wheel,) = Path(directory).glob("*.whl")
    with ZipFile(wheel) as archive:
        names = [
            n
            for n in archive.namelist()
            if n.startswith(package + "/") and not n.endswith("/")
        ]
        assert package + "/__init__.py" in names
        for name in names:
            assert (site / name).read_bytes() == archive.read(name), name
            if package == "corkboard":
                assert Path(name).read_bytes() == archive.read(name), name
        if package == "corkboard":
            assert {
                "corkboard/static/" + n for n in ("index.html", "app.js", "style.css")
            } <= set(names)
