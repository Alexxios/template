"""Remove disabled preview publishing and render the workspace README."""

import runpy
import sys
from pathlib import Path

ROOT = Path.cwd()
if {{ cookiecutter.pr_previews | tojson }} != "yes":
    (ROOT / ".github/workflows/publish-previews.yml").unlink()
    (ROOT / "scripts/reports/publish.py").unlink()
sys.path.insert(0, str(ROOT))
runpy.run_module("scripts.codegen.render", run_name="__main__")
