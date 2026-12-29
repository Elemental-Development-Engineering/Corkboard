"""Inventory locked runtime license declarations against the active installation."""

from importlib.metadata import distribution
import json, re
from pathlib import Path

from packaging.requirements import Requirement

names = []
for spec in re.findall(
    r"^[a-zA-Z0-9_.-]+==[^\\]+", Path("requirements.txt").read_text(), re.M
):
    r = Requirement(spec.strip())
    if not r.marker or r.marker.evaluate():
        names.append(r.name)
assert names
result = {}
for name in [*names, "elemental-joinery"]:
    d = distribution(name)
    m = d.metadata
    license = (
        m.get("License-Expression")
        or m.get("License")
        or [v for v in m.get_all("Classifier", []) if v.startswith("License ::")]
        or m.get_all("License-File")
    )
    if not license:
        raise ValueError(name)
    result[name] = [d.version, license]
for path, d in json.loads(Path("package-lock.json").read_text())["packages"].items():
    if path:
        result[path] = [d["version"], d["license"]]
print(json.dumps(result, indent=2))
