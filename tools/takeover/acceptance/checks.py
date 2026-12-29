# SPDX-License-Identifier: GPL-3.0-or-later
"""在上层安排的临时用户环境中复用已有事务、分包和诊断测试。"""
import os
from pathlib import Path
import sys
import unittest

from . import TESTS
from ..contract import ROOT, write


def main(dest):
    if (os.getenv("GSETTINGS_BACKEND") != "memory" or os.getenv("DBUS_SESSION_BUS_ADDRESS") != "disabled:"
            or Path.home().resolve().parent != ROOT / "build" or not Path.home().name.startswith(".acceptance-")):
        raise ValueError("只能从隔离的联合验收程序运行")
    sys.path.insert(0, str(ROOT / "tests"))
    suite = unittest.defaultTestLoader.loadTestsFromNames(TESTS)
    passed = []

    class Result(unittest.TextTestResult):
        def addSuccess(self, test):
            super().addSuccess(test)
            passed.append(test.id())

    result = unittest.TextTestRunner(verbosity=2, resultclass=Result).run(suite)
    write(dest / "checks.json", dict(passed=passed, count=result.testsRun))
    return 0 if result.wasSuccessful() and passed == list(TESTS) else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
