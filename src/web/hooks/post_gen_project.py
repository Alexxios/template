"""Render the initial workspace README."""

import runpy
import sys
from pathlib import Path

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT))
runpy.run_module("scripts.codegen.render", run_name="__main__")
