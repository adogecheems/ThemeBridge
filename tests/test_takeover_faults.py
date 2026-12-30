# SPDX-License-Identifier: GPL-3.0-or-later
"""离线回放故障证据。测试窗口数据均在临时目录中生成。"""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import cairo

from tools.takeover.contract import digest, write
from tools.takeover.faults.audit import (CSS_FILE, TARGET, USER_CSS, USER_PATH, audit, checksum,
                                         check_apply, diagnosis, injected, plugins, read, restored, validate_plan)
from tools.takeover.faults.worker import apply, inject


def plan(issues):
    return dict(operation="apply", style="soft", target=TARGET, login_changed=True,
                needs_confirmation=False, issues=issues)


def cli(before, after=None, body=None, code=0):
    return dict(before=before, after=before if after is None else after, code=code, body=body)


def diagnosis_body(key, config, terminal, active=True):
    row = dict(config=dict(status=config), entries=dict(terminal=dict(status=terminal)))
    return dict(style="soft" if active else None, high_contrast=False, frameworks={key: row})


class Plans(unittest.TestCase):
    def test_private_bundle_required(self):
        with tempfile.TemporaryDirectory() as tmp, patch("tools.takeover.faults.worker.HOME", Path(tmp)):
            (Path(tmp) / "bundle").mkdir()
            with self.assertRaises(RuntimeError):
                inject("gtk3")

    def test_exact_path_and_optional_component(self):
        early = dict(framework="qt6", source="session", keys=["QT_PLUGIN_PATH"], action="prepend")
        late = dict(early, source="login", action="late")
        absent = dict(framework="kirigami", source="component", keys=[], action="absent")
        validate_plan(plan([early, late]), "qt-path")
        validate_plan(plan([absent]), "kirigami")
        for case, issues in [("qt-path", [early]), ("qt-path", [late]), ("kirigami", []),
                             ("qt-path", [early, late, absent]), (None, [absent])]:
            with self.assertRaises(ValueError):
                validate_plan(plan(issues), case)

    def test_missing_extension_scope_is_explicit(self):
        issue = dict(framework="kirigami", source="component", keys=[], action="absent")
        review = plan([issue])
        configured = ["gtk3", "gtk4", "libadwaita", "qt5", "qt6", "quick"]
        response = dict(review, status="configured", configured_frameworks=configured,
                        next_step="Kirigami 未安装，请安装后重试。")
        step = dict(plan=cli({}, body=review), result=cli({}, body=response))
        check_apply(step, {}, "kirigami", require_scope=True)
        for changes in (dict(issues=[]), dict(configured_frameworks=configured + ["kirigami"]),
                        dict(configured_frameworks=configured[:-1]), dict(next_step="重新打开")):
            with self.assertRaises(ValueError):
                check_apply(dict(step, result=cli({}, body=dict(response, **changes))), {}, "kirigami")

    def test_unexpected_issue_never_confirmed(self):
        with patch("tools.takeover.faults.worker.cli", return_value=cli(
                {}, body=dict(plan([]), needs_confirmation=True, token="a" * 64))) as command:
            with self.assertRaises(ValueError):
                apply()
            self.assertEqual(command.call_count, 1)

    def test_confirmation_change_does_not_retry(self):
        with patch("tools.takeover.faults.worker.cli", side_effect=[
                cli({}, body=dict(plan([]), token="a" * 64)),
                cli({}, body=dict(status="confirmation_required"), code=1)]) as command:
            with self.assertRaises(RuntimeError):
                apply()
            self.assertEqual(command.call_count, 2)

    def test_two_same_color_plugins_need_distinct_identity(self):
        qt = dict(path="/bundle/qt/qt6/styles/theme.so", digest="a", identity=[8, 1, 1])
        other = dict(qt, path=USER_PATH + "/styles/theme.so", identity=[8, 1, 2])
        item = dict(mapped=dict(other=other), plugins=dict(managed=[], old=[]))
        normal = dict(mapped=dict(qt6=qt))
        plugins("qt-path", "fault", item, normal, dict(shadow="a"))
        for bad in (dict(identity=qt["identity"]), dict(path=qt["path"]), dict(digest="b")):
            with self.assertRaises(ValueError):
                plugins("qt-path", "fault", dict(item, mapped=dict(other=dict(other, **bad))),
                        normal, dict(shadow="a"))

    def test_quick_is_not_kirigami(self):
        data = diagnosis_body("kirigami", "unknown", "unknown")
        data["frameworks"]["quick"] = dict(config=dict(status="configured"), entries={})
        diagnosis("kirigami", "partial", data)
        data["frameworks"]["kirigami"]["config"]["status"] = "configured"
        with self.assertRaises(ValueError):
            diagnosis("kirigami", "partial", data)
        with self.assertRaises(ValueError):
            plugins("kirigami", "recovered", dict(mapped={}, plugins=dict(managed=["qt6", "quick"], old=[])),
                    {}, {})

    def test_gtk4_distinguishes_managed_edits_and_additional_import(self):
        rule = '@import url("file:///bundle/themes/ThemeBridge-soft-blue/gtk-4.0/accent-widgets.css");\n'
        extra = rule.replace("-soft-blue", "-blue")

        def state(css):
            return dict(css=css, files={CSS_FILE: checksum(css)})

        original = state(USER_CSS)
        managed = state("/* ThemeBridge begin */\n" + rule + "/* ThemeBridge end */\n" + USER_CSS)
        fault = state(managed["css"] + extra)
        edited = state(managed["css"].replace(rule, extra))
        self.assertEqual(injected("gtk4-replaced", managed, edited), USER_CSS)
        expected = injected("gtk4-import", managed, fault)
        self.assertEqual(expected, USER_CSS + extra)
        with self.assertRaises(ValueError):
            injected("gtk4-import", managed, edited)
        recovered = state(managed["css"] + "/* ThemeBridge paused-profile */")
        restored("gtk4-import", original, fault, recovered, state(expected), expected)
        with self.assertRaises(ValueError):
            restored("gtk4-import", original, fault, recovered, original, expected)


class SwitchEvidence(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.case = root = self.folder / "gtk3"
        root.mkdir()
        build = "f" * 64
        write(self.folder / "request.json", dict(version=1, build=build, cases=["gtk3"]))
        write(root / "complete.json", dict(case="gtk3", session="s", build=build))
        before = dict(gtk="'Adwaita'", entries=[], generated={}, css=USER_CSS, resources=dict(gtk3="a"),
                      files={CSS_FILE: checksum(USER_CSS)})
        normal = dict(before, gtk=f"'{TARGET}'", entries=[TARGET], generated=dict(GTK3_MODULES="/module"))
        missing = dict(normal, resources=dict(gtk3=None))
        error = dict(status="error", message="缺少 gtk3/libthemebridge-gtk3.so")
        legacy = dict(operation="apply", style="soft", target=TARGET, login_changed=True, status="configured")
        for name, old in (("apply", before), ("reapply", normal)):
            write(root / (name + ".json"), dict(plan=cli(old, body=plan([])), result=cli(old, normal, legacy)))
        rejected = cli(missing, body=error, code=1)
        write(root / "retry.json", dict(plan=rejected, result=rejected))
        write(root / "repair.json", dict(before=missing, after=normal))
        write(root / "restore.json", cli(normal, before))
        for n, (stage, state) in enumerate([("before", before), ("normal", normal), ("fault", missing),
                                            ("recovered", normal), ("after", before)], 1):
            dest = root / stage
            dest.mkdir()
            enabled = state == normal
            active = state != before
            body = diagnosis_body("gtk3", "configured" if enabled else "conflict" if active else "unknown",
                                  "configured" if enabled else "unknown", active)
            write(dest / "diagnosis.json", cli(state, body=body))
            module = dict(path="/module", digest="a") if enabled else None
            win = dict(instance=[n, 400 + n], xid=n, command=["-m", "tools.takeover.faults.switch"], exited=True,
                       module=module, environment=state["generated"])
            for event in ("ready", "press", "release"):
                win[event] = dict(event=event, center=[160, 90], theme=state["gtk"].strip("'"), xid=n,
                                  marked=active, pressed=enabled and event == "press")
            image = cairo.ImageSurface(cairo.FORMAT_ARGB32, 320, 180)
            image.write_to_png(str(dest / "main.png"))
            if enabled:
                ctx = cairo.Context(image)
                ctx.set_source_rgb(1, 0, 0)
                ctx.rectangle(155, 85, 10, 10)
                ctx.fill()
            image.write_to_png(str(dest / "active.png"))
            win["hashes"] = {k: digest(dest / (k + ".png")) for k in ("main", "active")}
            write(dest / "window.json", win)

    def test_repair_is_not_automatic(self):
        self.assertIn("测试台还原", audit(self.folder)[0])
        with self.assertRaises(ValueError):
            audit(self.folder, require_scope=True)
        (self.case / "repair.json").unlink()
        with self.assertRaises(FileNotFoundError):
            audit(self.folder)

    def test_missing_window_or_changed_input_fails(self):
        path = self.case / "normal/active.png"
        path.write_bytes((self.case / "normal/main.png").read_bytes())
        with self.assertRaises(ValueError):
            audit(self.folder)
        path.unlink()
        with self.assertRaises((OSError, cairo.Error)):
            audit(self.folder)

    def test_lost_event_stale_instance_and_false_success(self):
        for path, fields, value in (
                ("fault/window", ("press", "pressed"), True),
                ("recovered/window", ("instance",), [2, 402]),
                ("normal/window", ("exited",), False),
                ("normal/window", ("press", "pressed"), False),
                ("fault/diagnosis", ("body", "frameworks", "gtk3", "entries", "terminal", "status"), "effective"),
                ("retry", ("result", "code"), 0),
                ("retry", ("plan", "after", "css"), "changed"),
                ("restore", ("after", "entries"), [TARGET])):
            with self.subTest(path=path, fields=fields):
                target = (self.case / path).with_suffix(".json")
                original = read(target)
                changed = node = deepcopy(original)
                for field in fields[:-1]:
                    node = node[field]
                node[fields[-1]] = value
                write(target, changed)
                with self.assertRaises(ValueError):
                    audit(self.folder)
                write(target, original)
