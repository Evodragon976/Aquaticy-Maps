"""Die Fassung steht ueberall gleich, und die Abhaengigkeiten sind ueberall dieselben."""

import re
import tomllib
from pathlib import Path

from maps import __version__

ORT = Path(__file__).resolve().parents[1]


def test_one_version_everywhere():
    projekt = tomllib.loads((ORT / "pyproject.toml").read_text("utf-8"))
    assert projekt["project"]["version"] == __version__
    assert (ORT / "README.md").read_text("utf-8").startswith(f"# Aquaticy Maps {__version__}\n")
    assert f"\n## {__version__} (" in (ORT / "CHANGELOG.md").read_text("utf-8")
    fest = set((ORT / "constraints.txt").read_text("utf-8").split())
    assert fest == set(projekt["tool"]["uv"]["constraint-dependencies"])
    noetig = {re.split(r"[<>=]", d)[0] for d in projekt["project"]["dependencies"]}
    assert noetig <= {d.split("==")[0] for d in fest}
