"""Helpers for testing scripts in generated projects."""

import importlib.util
import sys


def load_script(project, name, monkeypatch):
    monkeypatch.syspath_prepend(str(project))
    for key in list(sys.modules):
        if key == "scripts" or key.startswith("scripts."):
            monkeypatch.delitem(sys.modules, key)
    spec = importlib.util.spec_from_file_location(
        name.replace("/", "_"), project / f"scripts/{name}.py"
    )
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    spec.loader.exec_module(module)
    return module
