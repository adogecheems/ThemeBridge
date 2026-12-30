# SPDX-License-Identifier: GPL-3.0-or-later
"""联合采集不得跨提交、跨产物或以旧成功覆盖新失败。"""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tools.visual.workspace import joint


class JointTests(TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)/"evidence"
        self.spec = joint.plan()
        self.build = dict(commit="A", workspace="S", core="C",
                          builds={f: dict(bundle="B", spec="P", frontend=f) for f in joint.FRONTENDS})

    def prepare(self):
        with patch.object(joint.matrix, "prepare", return_value=self.build):
            joint.initialize(self.root, self.spec)

    def test_all_five_groups_are_predeclared(self):
        parts = self.spec["sections"]
        self.assertEqual({k: len(v) for k, v in parts.items()},
                         dict(matrix=840, journeys=126, wayland=28, editor=14, files=14))
        for section in parts.values():
            self.assertEqual({(c["framework"], c["layout"]) for c in section.values()},
                             {(f, l) for f in joint.FRONTENDS for l in ("modern", "classic")})

    def test_modified_plan_and_old_revision_rejected(self):
        self.prepare()
        self.assertEqual(joint.check(self.root, self.spec, resume=False), self.build)
        with patch.object(joint.matrix, "identity", return_value=dict(self.build, commit="B")):
            with self.assertRaisesRegex(ValueError, "提交"):
                joint.check(self.root, self.spec, resume=True)
        amended = deepcopy(self.spec)
        amended["sections"]["files"].popitem()
        joint.write(self.root/"plan.json", amended)
        with self.assertRaisesRegex(ValueError, "联合计划"):
            joint.check(self.root, self.spec, resume=False)

    def test_cross_build_and_filtered_matrix_rejected(self):
        self.prepare()
        part = self.root/"journeys"
        changed = deepcopy(self.build)
        changed["builds"]["quick"]["executable"] = "other"
        joint.write(part/"build.json", changed)
        with self.assertRaisesRegex(ValueError, "不一致"):
            joint.check(self.root, self.spec, resume=False)
        joint.write(part/"build.json", self.build)
        joint.write(part/"plan.json", joint.matrix.get_plan(dict(matrix="journeys", framework="quick")))
        with self.assertRaisesRegex(ValueError, "完整矩阵"):
            joint.check(self.root, self.spec, resume=False)

    def test_file_report_requires_same_bundle_and_replay(self):
        self.root.mkdir()
        joint.write(self.root/"joint-exit.json", {"ok": True})
        joint.write(self.root/"result.json", {"steps": [{}, {}]})
        case = self.spec["sections"]["files"]["qt5-classic"]
        build = dict(self.build["builds"]["qt5"], **joint.inputs())
        with patch.object(joint.files, "audit", return_value=build):
            self.assertEqual(joint.inspect("files", self.root, case, self.build)["frames"], 2)
        for key in ("frontend", "filemodel", "replay", "filecheck", "bundle"):
            with patch.object(joint.files, "audit", return_value={**build, key: "other"}):
                with self.assertRaisesRegex(ValueError, "同版"):
                    joint.inspect("files", self.root, case, self.build)

    def test_resume_keeps_failed_attempt_and_audit_uses_latest(self):
        self.root.mkdir()
        case = {"qt5-classic": self.spec["sections"]["editor"]["qt5-classic"]}
        def execute(dest, options):
            dest.mkdir()
            if dest.name == "run-1":
                raise RuntimeError("输入法未启动")
            joint.write(dest/"result.json", {"steps": [{}]})

        def check(run):
            return joint.supplemental(self.root, "editor", case, self.build, run=run)
        with patch.object(joint.editor, "run", side_effect=execute) as calls, patch.object(joint.editor, "audit"):
            self.assertEqual(joint.counts(check(False))["notRun"], 1)
            self.assertEqual(joint.counts(check(True))["failed"], 1)
            second = joint.counts(check(True))
            self.assertEqual(second, dict(total=1, failed=0, retried=1, frames=1, passed=1, notRun=0))
            self.assertEqual(joint.counts(check(True)), second)
            self.assertEqual(calls.call_count, 2)
            folder = self.root/"cases"/"qt5-classic"
            self.assertIn("输入法未启动", (folder/"run-1"/"joint-exit.json").read_text())
            (folder/"run-3").mkdir()
            self.assertEqual(joint.counts(check(False))["failed"], 1)
            self.assertEqual(calls.call_count, 2)
