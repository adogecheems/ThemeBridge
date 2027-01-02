# SPDX-License-Identifier: GPL-3.0-or-later
"""离线复核多应用入口。模拟输入不接触桌面或用户应用。"""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import cairo

from tools.takeover.applications import (APPS, BROWSE, ROWS, command, expected_css,
                                         feedback, files_ready, identify_app, matrix, read_frame)
from tools.takeover.contract import (EXPECTED, PERSONAL, SOURCE, audit, digest, personal_plan,
                                     verify_personal, write)
from tools.takeover.report import render
from tools.takeover.review import apply_reviewed
from tools.takeover.verify import _runtime


def review(style, first=True):
    name = "ThemeBridge-pink" if style == "enhanced" else f"ThemeBridge-{style}-pink"
    return dict(operation="apply", style=style, target=name, login_changed=first,
                needs_confirmation=False, issues=[])


def configured(plan):
    return {k: plan[k] for k in ("operation", "target", "style", "login_changed")} | dict(status="configured")


def colors(style):
    main = dict.fromkeys(("browse", "first", "second", "third"), BROWSE[style])
    main["sidebar"] = EXPECTED[style]["sidebar"]
    selected, hover = ROWS[style]
    return main, dict(main, first=selected, second=selected, third=hover)


class TransferPanel(unittest.TestCase):
    def render(self, width, *, covered=False, mark_only=False, style="soft"):
        image = cairo.ImageSurface(cairo.FORMAT_RGB24, *APPS["qbittorrent"].size)
        ctx = cairo.Context(image)

        def paint(x, y, w, h, rgb):
            ctx.set_source_rgb(*(((rgb >> shift) & 255) / 255 for shift in (16, 8, 0)))
            ctx.rectangle(x, y, w, h)
            ctx.fill()

        side = EXPECTED[style]["sidebar"]
        paint(0, 0, 1240, 840, BROWSE[style])
        paint(0, 0, 1240, 84, EXPECTED[style]["bar"])
        if mark_only:
            for x, y in ((18, 178), (18, 375), (18, 565), (20, 659)):
                paint(x, y, 1, 1, side)
        else:
            paint(9, 90, width, 718, side)
        if covered:
            paint(10, 550, 95, 25, 0x123456)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"frame.png"
            image.write_to_png(str(path))
            return read_frame(path, "qbittorrent")

    def test_narrow_and_wide_panels_have_the_same_theme(self):
        for style in EXPECTED:
            with self.subTest(style=style):
                narrow = self.render(120, style=style)
                self.assertEqual(narrow, self.render(190, style=style))
                self.assertEqual(identify_app("qbittorrent", narrow), style)

    def test_missing_and_wrong_variant_stay_distinct(self):
        self.assertIsNone(identify_app("qbittorrent", self.render(0)))
        self.assertNotEqual(identify_app("qbittorrent", self.render(120, style="enhanced")), "soft")

    def test_one_sample_or_a_covered_anchor_is_not_enough(self):
        for option in ("mark_only", "covered"):
            with self.subTest(option=option), self.assertRaisesRegex(ValueError, "传输侧栏"):
                self.render(120, **{option: True})


class EntryMatrix(unittest.TestCase):
    def test_activation_only_clears_previously_published_keys(self):
        from tools.takeover.desktop import activation_values
        empty = {"generated": {}}
        old = {"generated": {"QT_STYLE_OVERRIDE": "Fusion"}}
        new = {"generated": {"GIO_EXTRA_MODULES": "/test", "QT_STYLE_OVERRIDE": "ThemeBridgeQt"}}
        self.assertEqual(activation_values(empty, None), {})
        self.assertEqual(activation_values(new, old), new["generated"])
        self.assertEqual(activation_values(old, new), {"QT_STYLE_OVERRIDE": "Fusion", "GIO_EXTRA_MODULES": ""})
        self.assertNotIn("GTK_THEME", activation_values(empty, new))

    def test_import_must_survive_restore_and_keep_the_planned_definition(self):
        request = dict(styles=[PERSONAL], **personal_plan([PERSONAL]))
        self.assertEqual(personal_plan(["standard"]), {})
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            first, last = root / "imported.tbtheme", root / "restored.tbtheme"
            output = json.dumps(json.loads(SOURCE.read_text()), separators=(",", ":"))
            first.write_text(output)
            last.write_text(output)
            report = dict(personal=dict(imported=digest(first), restored=digest(last)))
            verify_personal(root, request, report)
            for bad in (request | {"personal": "0" * 64}, {"styles": [PERSONAL]}):
                with self.assertRaisesRegex(ValueError, "个人主题"):
                    verify_personal(root, bad, report)
            for change in (output + "\n", output.replace("#e6f1f9", "#ffffff")):
                last.write_text(change)
                with self.assertRaisesRegex(ValueError, "个人主题"):
                    verify_personal(root, request, report)
            last.unlink()
            with self.assertRaisesRegex(ValueError, "个人主题"):
                verify_personal(root, request, report)
            last.symlink_to(first)
            with self.assertRaisesRegex(ValueError, "个人主题"):
                verify_personal(root, request, report)

    def test_routes_and_reuse_are_explicit(self):
        rows = list(matrix("combined", ["soft", "enhanced"], list(APPS)))
        self.assertEqual(len(rows), 9 * 4 + 4 + 1)
        self.assertEqual(len({tuple(row) for row in rows}), len(rows))
        index = rows.index(["soft", "nautilus", "dbus", "hold"])
        self.assertEqual(rows[index + 1], ["enhanced", "nautilus", "dbus", "resident"])
        self.assertIn(["enhanced", "nautilus", "dbus", "fresh"], rows)
        self.assertNotIn(["soft", "nautilus", "run", "fresh"], rows)
        for apps, entries in [(["nautilus"], ["dbus", "dbus"]), (["qbittorrent"], ["dbus"]),
                              (["kdeconnect-app"], ["file"]), (["nautilus"] * 2, ["terminal"])]:
            with self.assertRaises(ValueError):
                list(matrix("clean", ["soft"], apps, entries))
        with self.assertRaises(ValueError):
            list(matrix("override", ["soft"], ["nautilus"]))

    def test_real_routes_never_wrap_the_application(self):
        for _, app, entry, _ in matrix("clean", ["standard"], list(APPS)):
            cmd = command(app, entry, "clean")
            self.assertEqual(cmd[0], dict(menu="gtk-launch", terminal="bash", file="gio", dbus="gdbus")[entry])
            self.assertNotIn("themebridge", " ".join(cmd).lower().replace("/tmp/themebridge", ""))
            self.assertNotIn("override.sh", " ".join(cmd))
        self.assertIn("org.freedesktop.Application.Open", command("nautilus", "dbus", "clean"))
        self.assertIn("run", command("qbittorrent", "run", "override"))
        self.assertIn("override.sh", " ".join(command("qbittorrent", "terminal", "override")))

    def test_explicit_confirmation_is_one_shot_and_plan_is_not_saved_with_token(self):
        plan = review("soft") | dict(needs_confirmation=True, token="b" * 64, issues=[
            dict(framework="qt6", action="confirm", source="existing", keys=["QT_STYLE_OVERRIDE"]),
            dict(framework="quick", action="confirm", source="session", keys=["QT_QUICK_CONTROLS_STYLE"])])
        runner = Mock(side_effect=[json.dumps(plan), json.dumps(configured(plan))])
        step = dict(style="soft")
        apply_reviewed(runner, {}, step, "existing", True)
        self.assertEqual(runner.call_args_list[0].args[-2:], ("--preflight", "--json"))
        self.assertEqual(runner.call_args_list[1].args[-3:], ("--confirm", plan["token"], "--json"))
        self.assertNotIn("token", step["review"])
        runner = Mock(side_effect=[json.dumps(plan), RuntimeError("确认失效")])
        with self.assertRaisesRegex(RuntimeError, "失效"):
            apply_reviewed(runner, {}, dict(style="soft"), "combined", True)
        self.assertEqual(runner.call_count, 2)

    def test_unexpected_confirmation_or_unknown_keys_stop_before_write(self):
        for change in (dict(token=""), dict(style="standard"), dict(target="Adwaita"),
                       dict(needs_confirmation=True), dict(login_changed=False),
                       dict(issues=[dict(keys=["OTHER"], source="login")])):
            runner = Mock(return_value=json.dumps(review("soft") | dict(token="a"*64) | change))
            with self.assertRaises(ValueError):
                apply_reviewed(runner, {}, dict(style="soft"), "clean", True)
            runner.assert_called_once()

    def test_lost_proc_access_is_not_an_exit(self):
        from tools.takeover import window
        with patch.object(window, "instance", return_value=(72, 442)) as identity, \
                patch.object(window.os, "close") as close, patch.object(window.os, "pidfd_open", return_value=9), \
                patch.object(window.select, "poll") as poll:
            child = window.Process((72, 442), "nautilus")
            identity.return_value = None
            poll.return_value.poll.return_value = []
            self.assertIsNone(child.poll())
            close.assert_not_called()
            poll.return_value.poll.return_value = [(9, window.select.POLLIN)]
            self.assertEqual(child.poll(), 0)
            close.assert_called_once_with(9)
            with self.assertRaisesRegex(RuntimeError, "权限"):
                window.Process((72, 442), "nautilus")

    def test_list_wait_accepts_wrong_style_but_rejects_missing_files(self):
        image = cairo.ImageSurface(cairo.FORMAT_RGB24, *APPS["nautilus"].size)
        ctx = cairo.Context(image)
        ctx.set_source_rgb(.2, .4, .6)
        ctx.paint()
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "main.png"

        def inspect():
            image.write_to_png(str(path))
            return read_frame(path, "nautilus")

        def draw(x, y, w, h):
            ctx.set_source_rgb(.9, .8, .7)
            ctx.rectangle(x, y, w, h)
            ctx.fill()

        with self.assertRaisesRegex(ValueError, "完整七行"):
            inspect()
        for i in range(7):
            draw(262, 112 + i * 52, 15, 20)
        for i in range(7):
            with self.subTest(names=i), self.assertRaisesRegex(ValueError, "完整七行"):
                inspect()
            draw(285, 114 + i * 52, 40, 12)
        self.assertIsNone(identify_app("nautilus", inspect()))
        ctx.set_source_rgb(.2, .4, .6)
        ctx.rectangle(262, 112 + 3 * 52, 15, 20)
        ctx.fill()
        with self.assertRaisesRegex(ValueError, "完整七行"):
            inspect()

    def test_wait_for_listing_before_input_and_recheck_after_input(self):
        from tools.takeover import launch
        win = Mock(xid=42)
        win.windows.return_value = [42]
        actions = []
        win.capture.side_effect = lambda path, size, **kw: actions.append((path.name, kw.get("ready")))
        with patch.object(launch, "instances", return_value={win.process.identity}), \
                patch.object(launch, "key", side_effect=lambda win, *keys: actions.append(keys)), \
                patch.object(launch.time, "sleep"):
            launch.sample(win, Path("."), "nautilus", "menu")
            self.assertEqual(actions, [("main.png", files_ready), ("Home",), ("Shift_L", "Down"),
                                       ("active.png", files_ready)])
            actions.clear()
            win.capture.side_effect = RuntimeError("等待实窗超时")
            with self.assertRaisesRegex(RuntimeError, "超时"):
                launch.sample(win, Path("."), "nautilus", "menu")
            self.assertEqual(actions, [])

    def test_multiselect_and_hover_are_required(self):
        for style in BROWSE:
            main, active = colors(style)
            self.assertEqual(identify_app("nautilus", main), style)
            self.assertTrue(feedback("nautilus", main, active))
            self.assertFalse(feedback("nautilus", main, dict(active, second=main["second"])))
            self.assertFalse(feedback("nautilus", main, dict(active, third=active["first"])))
            self.assertIsNone(identify_app("nautilus", dict(main, sidebar=0)))
            bar = EXPECTED[style]["bar"]
            qt = dict(sidebar=main["sidebar"], menu=bar, bar=bar, browse=main["browse"], button=bar)
            self.assertEqual(identify_app("qbittorrent", qt), style)
            self.assertFalse(feedback("qbittorrent", qt, qt))
            self.assertTrue(feedback("qbittorrent", qt, dict(qt, button=0)))

    def test_qt_mapping_cannot_hide_fallback_or_stolen_path(self):
        row = dict(phase="soft", app="qbittorrent", entry="menu", mode="fresh",
                   requested="soft", configured=True, observed="soft", feedback=True, status="effective",
                   component=dict(name="工具栏按钮", effect="button.hover", status="effective",
                                  label="实际受控", reason="实测悬停"),
                   probe="soft", plugins=dict(managed=["qt6"], old=[]),
                   evidence=[[key, outcome, "已核对"] for key, outcome in
                             (("entry", "match"), ("config", "match"), ("qt6", "match"),
                              ("instance", "new"), ("window", "observed"), ("control", "match"))],
                   environment=dict(QT_STYLE_OVERRIDE="ThemeBridgeQt", QT_QUICK_CONTROLS_STYLE="ThemeBridgeQt",
                                    QT_PLUGIN_PATH="/test/build/bundle/qt/qt6"))
        _runtime(dict(profile="clean"), row, None, Path("/test"))
        for update in (dict(feedback=False), dict(observed="standard"), dict(entry="run"),
                       dict(environment=dict(row["environment"], QT_PLUGIN_PATH="/other")),
                       dict(evidence=row["evidence"] + [["control", "conflict", "局部回退"]])):
            with self.assertRaises(ValueError):
                _runtime(dict(profile="clean"), row | update, None, Path("/test"))


class EvidenceAudit(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.images = {}
        styles = ["soft", "enhanced"]
        plan = list(matrix("clean", styles, ["nautilus"], ["dbus"]))
        request = dict(version=2, profile="clean", styles=styles, apps=["nautilus"], entries=["dbus"],
                       build="a"*64, plan=plan)
        write(self.base / "request.json", request)
        self.data = dict(request=request, entries=[], steps=[], session="private", restored=True,
                         restore="已恢复", before={"entries": []}, after={"entries": []})
        for index, style in enumerate(styles):
            review_plan = review(style, index == 0)
            probe = self.base / style / "probe.log"
            probe.parent.mkdir()
            probe.write_text("模拟独立探针")
            stage = dict(entries=[review_plan["target"]], generated={"QT_PLUGIN_PATH": "/test/build/bundle/qt/qt6"})
            self.data["steps"].append(dict(style=style, review=review_plan, output=configured(review_plan),
                                           gtkTheme=review_plan["target"], config=stage, configured=True,
                                           probe=style, probeDigest=digest(probe)))
        for n, row in enumerate(plan):
            phase, app, entry, mode = row
            style = phase if phase in styles else None
            loaded = "soft" if mode == "resident" else style
            main, active = colors(loaded or "standard")
            identity = [1, 12] if mode == "resident" else [n, 10*n + 2]
            identity[0] += 10
            folder = self.base / "-".join(row)
            folder.mkdir()
            record = dict(phase=phase, app=app, entry=entry, mode=mode, instance=identity, busInstance=identity,
                          serviceActivation=True,
                          xid=n+7, startedAfter=10*n + 1, desktop=APPS[app].desktop, mime=None,
                          environment={"GIO_EXTRA_MODULES": "/test/build/bundle/gtk4/modules"} if style else {},
                          command=command(app, entry, "clean"), build=request["build"], main=main, active=active,
                          requested=style, observed=loaded or "standard", probe=style, configured=bool(style),
                          status="pending" if mode == "resident" else "effective" if style else "baseline",
                          feedback=True, plugins=dict(managed=["gtk4-module"] if style else [], old=[]), exited=True,
                          css=expected_css(style) if style and mode != "resident" else [], hashes={})
            checks = [("entry", "match"), ("config", "match"), ("control", "match"), ("window", "observed")]
            checks += ([("instance", "resident"), ("instance", "restart")] if mode == "resident" else
                       [("instance", "new"), ("libadwaita-profile", "match"), ("gtk4-module", "match")])
            record["evidence"] = [[name, outcome, "实窗"] for name, outcome in checks]
            if style:
                record["component"] = dict(name="文件列表选区", effect="row.selected", status=record["status"],
                                           label="待生效" if mode == "resident" else "实际受控", reason="实窗")
            for name in ("main", "active"):
                path = folder / (name + ".png")
                path.write_text(name + str(n))
                self.images[path] = record[name]
                record["hashes"][name] = digest(path)
            self.data["entries"].append(record)

    def verify(self, data):
        write(self.base / "result.json", data)
        with patch("tools.takeover.verify.read_frame", side_effect=lambda path, _: self.images[path]):
            return audit(self.base)

    def test_reused_instance_is_reported_separately(self):
        result = self.verify(self.data)
        render(self.base, result)
        html = (self.base / "index.html").read_text()
        for text in ("旧实例待重开", "D-Bus 激活", "关窗后复用", "文件列表选区（row.selected）实际受控"):
            self.assertIn(text, html)

    def test_changed_instance_or_missing_evidence_cannot_pass(self):
        for key, value in (("name", "相邻一行"), ("effect", "button.hover"), ("status", "unknown"),
                           ("label", "未测"), ("reason", "")):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "控件"):
                data = deepcopy(self.data)
                data["entries"][3]["component"][key] = value
                self.verify(data)
        for index, changes in [(2, dict(xid=8)), (2, dict(instance=[77, 12], busInstance=[77, 12])),
                               (2, dict(status="effective")), (3, dict(busInstance=None)),
                               (0, dict(serviceActivation=False)), (3, dict(serviceActivation=None)),
                               (3, dict(instance=[11, 12], busInstance=[11, 12])), (3, dict(exited=False)),
                               (3, dict(plugins=dict(managed=[], old=[]))), (3, dict(environment={})),
                               (3, dict(css=[])), (3, dict(command=["themebridge", "run", "nautilus"])),
                               (3, dict(status="unknown")), (3, dict(observed="soft")),
                               (3, dict(evidence=[["instance", "unknown", "权限不足"]])),
                               (3, dict(build="wrong")), (4, dict(environment={"GTK_THEME": "other"}))]:
            with self.subTest(change=changes), self.assertRaises(ValueError):
                data = deepcopy(self.data)
                data["entries"][index].update(changes)
                self.verify(data)

    def test_capture_error_survives_restoration(self):
        with self.assertRaisesRegex(ValueError, "原采集失败，文件列表未加载"):
            self.verify(self.data | dict(error="文件列表未加载"))

    def test_incomplete_or_damaged_output_cannot_pass(self):
        for item in [dict(restored=False), dict(incomplete={"status": "unknown"}), dict(entries=[]),
                     dict(after={"entries": ["ThemeBridge-pink"]})]:
            with self.assertRaises(ValueError):
                self.verify(self.data | item)
        next(iter(self.images)).unlink()
        with self.assertRaisesRegex(ValueError, "图像|实窗"):
            self.verify(self.data)
