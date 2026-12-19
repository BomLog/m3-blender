# -*- coding: utf-8 -*-
"""Run the Blender-side test suite.

    blender --background --factory-startup --python tests/run_blender.py
"""

import sys
import os
import unittest

# keep the suite deterministic: the viewer's simulator is covered
# by its own test
os.environ.setdefault('SC2M3_BACKEND', 'builtin')
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "addons"))
sys.path.insert(0, str(HERE.parent / "tools"))


def main():
    loader = unittest.TestLoader()
    suite = loader.discover(str(HERE), pattern="test_blender_*.py", top_level_dir=str(HERE))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    code = main()
    sys.exit(code)
