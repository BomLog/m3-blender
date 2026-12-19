# -*- coding: utf-8 -*-
"""Run the M3 test suite.

    python tests/run.py              # everything that does not need Blender
    python tests/run.py test_read    # a single module
"""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "tools"))


def main(argv):
    loader = unittest.TestLoader()
    if argv:
        names = [arg.removesuffix(".py") for arg in argv]
        suite = loader.loadTestsFromNames(names)
    else:
        # test_blender_*.py needs bpy and runs through run_blender.py
        suite = unittest.TestSuite()
        for path in sorted(HERE.glob("test_*.py")):
            if path.name.startswith("test_blender_"):
                continue
            suite.addTests(loader.loadTestsFromName(path.stem))

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
