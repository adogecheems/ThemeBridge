# SPDX-License-Identifier: GPL-3.0-or-later
"""离线报告不依赖网络，也不执行诊断文本中的标记。"""
import json
from pathlib import Path
import tempfile
import unittest

from tools.visual.report import write_report


class VisualReportTests(unittest.TestCase):
    def test_error_only_report_keeps_diagnostics_as_data(self):
        error = '解析失败 </script><img src="https://example.invalid/test.png">'
        report = dict(commit="1234567", dirty=True, errors=[error], comparisons=[], tolerance=1)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_report(root, report)
            html = (root / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("<img src=", html)
        payload = html.split('<script type="application/json" id="results">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(payload), report)
