# -*- coding: utf-8 -*-
"""Shared helpers for the M3 test suite."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "tests" / "data"
_VIEWER_ENV = os.environ.get("SC2M3_VIEWER_PATH", "").strip()
DDS_VIEWER = Path(_VIEWER_ENV) if _VIEWER_ENV else None

sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))

from _bootstrap import load_core  # noqa: E402

core = load_core()
M3Document = core.document.M3Document
vertexfmt = core.vertexfmt


def sample(name):
    """Path to a test model, or None when the asset is not available."""
    path = DATA / name
    return path if path.exists() else None


# Reference values measured with the independent parser in dds_viewer/m3_model.py.
EXPECTED = {
    "Marine.m3": dict(vertices=1678, triangles=1072, bones=38, regions=2, batches=2,
                      sequences=24, material_refs=1, stride=36, flags=0x0186007D),
    "Zealot.m3": dict(vertices=2647, triangles=2871, bones=43, regions=2, batches=2,
                      sequences=20, material_refs=6, stride=36, flags=0x0186007D),
}


def model_name(doc):
    """The internal model name stored in MODL.model_name."""
    return ''.join(chr(c) for c in doc[doc.model.model_name] if c != 0)


def counts(doc):
    """Geometry counts for a loaded document."""
    model = doc.model
    stride = vertexfmt.vertex_stride(model.vertex_flags)
    divisions = doc[model.divisions]
    first = divisions[0] if len(divisions) else None

    return dict(
        vertices=len(doc[model.vertices]) // stride if stride else 0,
        triangles=(len(doc[first.faces]) // 3) if first else 0,
        bones=len(doc[model.bones]),
        regions=(len(doc[first.regions]) if first else 0),
        batches=(len(doc[first.batches]) if first else 0),
        sequences=len(doc[model.sequences]),
        material_refs=len(doc[model.material_references]),
        stride=stride,
        flags=model.vertex_flags,
    )
