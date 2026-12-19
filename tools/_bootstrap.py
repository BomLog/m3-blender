# -*- coding: utf-8 -*-
"""Load the M3 core without Blender, for tools and tests."""

import importlib.util
import pathlib
import sys

CORE_DIR = pathlib.Path(__file__).resolve().parents[1] / "addons" / "sc2_m3" / "core"


def load_core(name="m3core"):
    """Import ``addons/sc2_m3/core`` as a standalone package."""
    if name in sys.modules:
        return sys.modules[name]

    spec = importlib.util.spec_from_file_location(
        name, CORE_DIR / "__init__.py", submodule_search_locations=[str(CORE_DIR)])
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load M3 core from {CORE_DIR}")

    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module
