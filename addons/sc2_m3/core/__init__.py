# -*- coding: utf-8 -*-
"""SC2 M3 core: binary read/write for .m3 and .m3a files.

This package has no Blender dependency, so it can be exercised with a plain
Python interpreter:

    import importlib.util, sys, pathlib
    core = pathlib.Path("addons/sc2_m3/core")
    spec = importlib.util.spec_from_file_location(
        "m3core", core / "__init__.py", submodule_search_locations=[str(core)])
    mod = importlib.util.module_from_spec(spec)
    sys.modules["m3core"] = mod
    spec.loader.exec_module(mod)

Ported from m3studio / m3addon (GPL-2.0).
"""

from . import (anim_compat, anim_sampling, attachments, animations, behaviors,
               casc, fuzzy_match,
               model_builder, object_naming,
               priority,
               effects, errors, materials, particle_sim, references, schema,
               vertexfmt, document)  # noqa: F401

__all__ = ["anim_compat", "anim_sampling", "attachments", "animations",
           "behaviors", "fuzzy_match", "model_builder", "object_naming", "priority",
           "effects", "errors", "materials", "particle_sim",
           "references", "schema", "vertexfmt", "document"]
