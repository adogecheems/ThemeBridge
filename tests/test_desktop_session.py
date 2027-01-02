# SPDX-License-Identifier: GPL-3.0-or-later
"""桌面采集必须区分登录、入口和目标实例。这里只核对判据，不模拟成实窗证据。"""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from tools.desktop_session.activation import executable_files
from tools.desktop_session.host import assess_windows, choose_login, command, validate_source, verify
from tools.desktop_session.protocol import (
    FRAMEWORKS, GUEST, PREFIX, digest, expected_env, guard, review_apply, review_result, schedule, sync_running,
    validate_sessions, write,
)


def sample(mode):
    rows = []
    for index, (user, phase) in enumerate(schedule(mode)):
        active = phase in ("active", "quick-apply")
        quick = phase.startswith("quick-")
        row = dict(account=user, phase=phase, shell=210 + index, desktop="GNOME",
                   session=dict(Id=str(index + 1), User="1001" if user == "fresh" else "1002",
                                Type="wayland", State="active", Service="gdm-autologin", Class="user"),
                   manager=str(index + 1 - int(quick)), original="present" if user == "existing" else None,
                   launcher=expected_env(user, active), terminal=expected_env(user, active),
                   shellProcess=dict(pid=210 + index, exe="gnome-shell", ticks=10 + index,
                                     env=expected_env(user, active)),
                   dbus=dict(pid=452 + index, exe="python3.14", ticks=35 + index, env=expected_env(user, active)),
                   userManager=expected_env(user, active))
        if phase == "apply":
            row.update(entry="ThemeBridge-soft-pink", confirmed=user == "existing")
        if phase != "apply":
            plugins = ["kirigami", "quick", "widgets"] if active else []
            observed = dict(pid=1000 + index, focused=True, hidden=False, overview=False,
                            appId="org.kde.kdeconnect.app.desktop", sequence=7, frame=[100, 70, 930, 670],
                            client=0, pointer=[816, 160], since=900, stamp=2000000)
            row["menu"] = dict(pid=1000 + index, ticks=100 + index, exe="kdeconnect-app", plugins=plugins,
                               before=observed, after=dict(observed, stamp=3400000), env=expected_env(user, active))
        if phase == "active":
            entries = ["ThemeBridge-soft-pink", "ThemeBridge-soft-teal",
                       "ThemeBridge-soft-teal-dark", "ThemeBridge-teal-dark"]
            row.update(entries=entries, checks=[], watching=True)
            for style, entry in (("soft", entries[0]), ("enhanced", entries[-1])):
                gtk = dict(mapped=True, marker=True, module=True, theme=entry)
                qt = dict(loaded=True, styleId=style, fallbackReason="", drawingFallbackReason="")
                frameworks = {k: (gtk if k in FRAMEWORKS[:3] else qt).copy() for k in FRAMEWORKS}
                row["checks"].append(dict(entry=entry, style=style, frameworks=frameworks))
        if phase == "restored":
            row.update(gtk="Adwaita", residue=[], manual=["teal", "prefer-dark"], watching=False)
        if quick:
            entries = {k: dict(status="unknown") for k in ("menu", "terminal", "file", "dbus")}
            status = dict(style="soft" if active else None,
                          frameworks={key: dict(entries=entries) for key in FRAMEWORKS})
            row.update(gtk="ThemeBridge-soft-pink" if active else "Adwaita", watching=active, status=status)
        rows.append(row)
    return rows


class DesktopSessionTests(unittest.TestCase):
    def test_only_executable_mappings_of_current_files_identify_plugins(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            module = root / "控件 模块.so"
            module.write_bytes(b"sample")
            info = module.stat()
            device = f"{os.major(info.st_dev):02x}:{os.minor(info.st_dev):02x}"
            entry = f"10-20 r-xp 0000 {device} {info.st_ino} {module}\n"
            maps = root / "maps"
            maps.write_text(entry)
            self.assertEqual(executable_files(root), {str(module)})
            for invalid in (entry.replace("r-xp", "r--p"), entry.replace(device, "ff:ffff"),
                            entry.replace(str(info.st_ino) + " ", "0 "), entry.rstrip() + " (deleted)\n"):
                maps.write_text(invalid)
                self.assertEqual(executable_files(root), set())
            maps.write_text(entry)
            module.rename(root / "旧版")
            module.write_bytes(b"sample")
            self.assertEqual(executable_files(root), set())

    def test_isolation(self):
        guard(GUEST, "/home/fresh", 1001)
        for args in ((GUEST, "/tmp", 1001), (GUEST, "/home/existing", 1001),
                     ("", "/root", 0), (GUEST + "-other", "/root", 0)):
            with self.assertRaises(ValueError):
                guard(*args)
        cmd = command("qemu", Path("guest"), "initram", "local", "kernel")
        self.assertEqual(cmd[cmd.index("-nic") + 1], "none")
        self.assertEqual(cmd[cmd.index("-display") + 1], "none")
        self.assertNotIn("-drive", cmd)
        self.assertTrue(cmd[cmd.index("-virtfs") + 1].endswith("readonly=on"))
        self.assertIn(GUEST, cmd[cmd.index("-append") + 1].split())

    def test_boot_and_capture_must_agree_on_source_and_build(self):
        source = dict(commit="abc", build="build-id", bundle="bundle-id", harness="harness-id",
                      foreground=5, activationReview=True)
        plan = dict(mode="rapid", **source)
        self.assertEqual(validate_source(plan, {"source": source}), 5)
        for key in source:
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_source(plan, {"source": dict(source, **{key: "changed"})})
        with self.assertRaises(ValueError):
            validate_source(plan, {})
        with self.assertRaises(ValueError):
            validate_source(dict(plan, foreground=4), {"source": source})

    def test_review_requires_the_exact_user_and_predefined_legacy_conflicts(self):
        target = "ThemeBridge-soft-pink"
        basic = dict(operation="apply", style="soft", target=target, login_changed=True)
        issues = [dict(framework=f, source=source, action="confirm", keys=keys)
                  for source in ("existing", "manager", "session") for f, keys in (
                      ("qt5", ["QT_STYLE_OVERRIDE", "QT_PLUGIN_PATH"]),
                      ("qt6", ["QT_STYLE_OVERRIDE", "QT_PLUGIN_PATH"]),
                      ("quick", ["QT_QUICK_CONTROLS_STYLE", "QML_IMPORT_PATH"]),
                      ("kirigami", ["QT_QUICK_CONTROLS_STYLE", "QML_IMPORT_PATH", "QT_PLUGIN_PATH"]))]
        plan = dict(**basic, issues=issues, needs_confirmation=True, activation="refresh")

        def examine(review, user="existing"):
            review_apply(user, "soft", target, True, review, activation=True)

        examine(plan)
        examine(dict(plan, issues=[], needs_confirmation=False), user="fresh")
        with self.assertRaises(ValueError):
            examine(plan, user="fresh")
        for change in (dict(target="other"), dict(operation="migrate"), dict(login_changed=False),
                       dict(token="hidden"), dict(issues=issues[1:]), dict(issues=issues + issues[:1])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                examine(dict(plan, **change))
        for change in (dict(source="desktop"), dict(framework="gtk3"), dict(keys=["QT_STYLE_OVERRIDE"]),
                       dict(action="prepend"), dict(keys=["GTK_THEME"])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                examine(dict(plan, issues=[dict(issues[0], **change), *issues[1:]]))
        result = dict(**basic, status="configured", activation="refresh", issues=issues,
                      configured_frameworks=list(FRAMEWORKS))
        review_result(plan, result, activation=True)
        for update in (dict(issues=[]), dict(configured_frameworks=list(FRAMEWORKS[:-1])), dict(style="enhanced")):
            with self.assertRaises(ValueError):
                review_result(plan, dict(result, **update), activation=True)
        old = dict(**basic, issues=[issue for issue in issues if issue["source"] != "manager"],
                   needs_confirmation=True)
        review_apply("existing", "soft", target, True, old, activation=False)
        with self.assertRaises(ValueError):
            examine(old)

    def test_account_of_first_boot_depends_on_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config"
            cfg.write_text("[daemon]\nAutomaticLoginEnable=True\nAutomaticLogin=fresh\n")
            choose_login(cfg, "rapid")
            self.assertIn("AutomaticLogin=existing", cfg.read_text().splitlines())
            with self.assertRaises(ValueError):
                choose_login(cfg, "full")

    def test_full_has_distinct_sessions_and_accounts(self):
        self.assertFalse(validate_sessions("full", sample("full")))
        for key in ("manager", "shell", "session"):
            records = sample("full")
            records[2][key] = records[0][key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_sessions("full", records)
        with self.assertRaises(ValueError):
            validate_sessions("full", sample("full")[1:])

    def test_one_terminal_cannot_stand_for_another_entry(self):
        for source in ("terminal", "launcher", "userManager"):
            rows = sample("full")
            rows[4][source]["QT_STYLE_OVERRIDE"] = "Fusion"
            with self.subTest(channel=source), self.assertRaises(ValueError):
                validate_sessions("full", rows)

    def test_dbus_activation_and_shell_are_independent_sources(self):
        for source in ("dbus", "shellProcess"):
            for mode in ("full", "rapid"):
                rows = sample(mode)
                rows[1][source]["env"] = expected_env(rows[1]["account"], False)
                if mode == "rapid":
                    self.assertEqual([w["source"] for w in validate_sessions(mode, rows)], [source])
                else:
                    with self.assertRaises(ValueError):
                        validate_sessions(mode, rows)
        for source, replacement in (("dbus", dict(pid=0)), ("dbus", dict(ticks=1)),
                                    ("dbus", dict(exe="kgx")), ("shellProcess", dict(pid=999)),
                                    ("shellProcess", dict(exe="kgx")), ("shellProcess", dict(env={}))):
            rows = sample("rapid")
            rows[1][source].update(replacement)
            with self.subTest(source=source, change=replacement), self.assertRaises(ValueError):
                validate_sessions("rapid", rows)
        rows = sample("rapid")
        rows[1]["dbus"] = rows[0]["dbus"]
        with self.assertRaisesRegex(ValueError, "重复使用旧实例"):
            validate_sessions("rapid", rows)

    def test_activation_service_is_not_the_sync_service(self):
        service = "dbus-:1.2-org.themebridge.TestActivation@0.service loaded active running"
        self.assertFalse(sync_running(service))
        self.assertFalse(sync_running(""))
        self.assertTrue(sync_running(service + "\n" + r"app-themebridge\x2dsync@autostart.service loaded active running"))
        self.assertTrue(sync_running(r"app-gnome-themebridge\x2dsync-1935.scope loaded active running"))
        self.assertFalse(sync_running(r"app-gnome-themebridge\x2dsync-1935.scope.other loaded active running"))
        self.assertFalse(sync_running(r"app-gnome-themebridge\x2dsync-old.scope loaded active running"))

    def test_guest_service_only_keeps_requested_environment(self):
        from tools.desktop_session.activation import environment, service_file
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "environ").write_bytes(b"PATH=/tmp\0A=1=2\0B=\0C=other\0")
            self.assertEqual(environment(root, ("A", "B", "D")), dict(A="1=2", B="", D=None))
        self.assertIn("Exec=/usr/bin/python3 /opt/session/guest.py activation",
                      service_file("/opt/session/guest.py").splitlines())

    def test_menu_requires_correct_executable_and_plugins(self):
        for update in (dict(pid=0), dict(exe="kdeconnect-indicator"), dict(plugins=["quick", "widgets"])):
            rows = sample("full")
            rows[1]["menu"].update(update)
            with self.subTest(update=update), self.assertRaises(ValueError):
                validate_sessions("full", rows)

    def test_snapshot_requires_the_same_visible_foreground(self):
        for update in (dict(pid=3), dict(focused=False), dict(hidden=True), dict(overview=True),
                       dict(frame=[100, 70, 730, 480]), dict(frame=[0, 0, 1300, 801]),
                       dict(since=1400), dict(sequence=8), dict(stamp=1800000)):
            rows = sample("smoke")
            rows[0]["menu"]["after"].update(update)
            with self.subTest(change=update), self.assertRaises(ValueError):
                validate_sessions("smoke", rows)
        rows = sample("full")
        del rows[1]["menu"]["before"]
        with self.assertRaisesRegex(ValueError, "前台"):
            validate_sessions("full", rows)

    def test_control_and_fallback_are_checked_separately(self):
        for key, field, value in (("gtk3", "module", False), ("gtk4", "mapped", False),
                                  ("gtk4", "module", False), ("libadwaita", "module", False),
                                  ("libadwaita", "marker", False), ("qt5", "styleId", "soft"),
                                  ("qt6", "drawingFallbackReason", "unknown"),
                                  ("quick", "loaded", False), ("kirigami", "fallbackReason", "missing")):
            rows = sample("full")
            rows[1]["checks"][1]["frameworks"][key][field] = value
            with self.subTest(framework=key), self.assertRaises(ValueError):
                validate_sessions("full", rows)

    def test_restore_must_preserve_user_choices(self):
        for update in (dict(residue=["old"]), dict(watching=True), dict(original="modified"),
                       dict(manual=["blue", "default"])):
            rows = sample("full")
            rows[-1].update(update)
            with self.subTest(update=update), self.assertRaises(ValueError):
                validate_sessions("full", rows)

    def test_quick_login_preserves_failures(self):
        records = sample("rapid")
        self.assertFalse(validate_sessions("rapid", records))
        records[1]["terminal"] = expected_env("existing", False)
        warnings = validate_sessions("rapid", records)
        self.assertEqual([(w["phase"], w["source"]) for w in warnings], [("quick-apply", "terminal")])
        records[1]["status"]["frameworks"]["quick"]["entries"]["menu"]["status"] = "effective"
        with self.assertRaises(ValueError):
            validate_sessions("rapid", records)

    def test_quick_menu_reports_measured_conflict_pending_and_recovery_separately(self):
        def reports():
            return {f"{i:02}-window.png": dict(matchesSoft=i <= 2, measured={"bar": i <= 2})
                    for i in range(1, 5)}
        rows = sample("rapid")
        colors = reports()
        warnings = validate_sessions("rapid", rows)
        self.assertFalse(assess_windows(rows, colors, warnings))
        self.assertEqual([color["verdict"] for color in colors.values()],
                         ["effective", "effective", "restored", "restored"])
        rows[1]["menu"]["env"] = expected_env("existing", False)
        warnings = validate_sessions("rapid", rows)
        self.assertFalse(assess_windows(rows, colors, warnings))
        self.assertEqual(colors["01-window.png"]["verdict"], "pending")
        rows[1]["menu"]["plugins"] = []
        colors["03-window.png"]["measured"] = {"bar": "different"}
        self.assertTrue(assess_windows(rows, colors, warnings))
        self.assertEqual([color["verdict"] for color in colors.values()],
                         ["conflict", "effective", "conflict", "restored"])
        self.assertEqual([w["source"] for w in warnings], ["menu", "menu", "menu"])
        colors["02-window.png"]["matchesSoft"] = False
        self.assertTrue(assess_windows(rows, colors, []))
        rows[1]["status"]["frameworks"]["gtk3"]["entries"]["terminal"]["status"] = "effective"
        with self.assertRaises(ValueError):
            validate_sessions("rapid", rows)

    @patch("tools.desktop_session.display.time.sleep")
    def test_move_from_blank_on_repeated_target_and_never_click_without_hover(self, _sleep):
        from tools.desktop_session.display import Display
        fake = Mock(dest=Path("/test"))
        fake.shot.return_value = dict(name="point.png")
        with patch("tools.desktop_session.display.pointed", side_effect=[False] * 5 + [True]):
            Display.click_app(fake, 2, 816, 160)
        self.assertEqual([item.args for item in fake.move.call_args_list],
                         [(120, 410), (816, 160), (160, 440), (816, 160)])
        self.assertEqual(fake.send.call_count, 2)
        fake.reset_mock()
        with patch("tools.desktop_session.display.pointed", return_value=False), self.assertRaises(ValueError):
            Display.click_app(fake, 2, 816, 160)
        fake.send.assert_not_called()

    @patch("tools.desktop_session.display.time.sleep")
    def test_search_waits_for_overview_and_retries_activities(self, _sleep):
        from tools.desktop_session.display import Display
        fake = Mock(dest=Path("/test"))
        fake.shot.return_value = dict(name="menu.png")
        with patch("tools.desktop_session.display.overview_shown", side_effect=[False] * 8 + [True, False, True, True]), \
                patch("tools.desktop_session.display.kde_target", return_value=(640, 160)):
            self.assertEqual(Display.search(fake, 2)[1], (640, 160))
        fake.move.assert_called_with(26, 16)
        self.assertEqual(fake.send.call_count, 2)
        self.assertEqual([item.args[0] for item in fake.key.call_args_list],
                         ["meta_l", "esc", "k", "d", "e", "spc", "c", "o", "n", "n", "e", "c", "t"])
        fake.reset_mock()
        with patch("tools.desktop_session.display.overview_shown", return_value=False), self.assertRaises(ValueError):
            Display.search(fake, 2)
        self.assertFalse(any(item.args[0] not in ("meta_l", "esc") for item in fake.key.call_args_list))
        fake.click_app.assert_not_called()

    def test_overview_requires_empty_prompt_and_dock_even_when_icons_are_missing(self):
        import cairo
        from tools.desktop_session.display import overview_shown
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "overview.png"
            for bar, dock, prompt in ((False, True, True), (True, False, True), (True, True, False),
                                      (True, True, True)):
                frame = cairo.ImageSurface(cairo.FORMAT_RGB24, 1280, 800)
                paint = cairo.Context(frame)
                paint.set_source_rgb(.13, .13, .15)
                paint.paint()
                if bar:
                    paint.set_source_rgb(.25, .25, .27)
                    paint.rectangle(455, 44, 370, 37)
                    paint.fill()
                if dock:
                    paint.set_source_rgb(.22, .22, .23)
                    paint.rectangle(430, 688, 420, 100)
                    paint.fill()
                if prompt:
                    paint.set_source_rgb(.75, .75, .75)
                    for start in range(497, 599, 4):
                        paint.rectangle(start, 56, 3, 12)
                        paint.fill()
                frame.write_to_png(str(path))
                self.assertEqual(overview_shown(path), bar and dock and prompt)
            paint.set_source_rgb(.45, .65, .70)
            paint.rectangle(480, 44, 320, 2)
            paint.fill()
            frame.write_to_png(str(path))
            self.assertFalse(overview_shown(path))

    def test_match_highlight_on_each_target_after_search(self):
        import cairo
        from tools.desktop_session.display import kde_target, pointed
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "point.png"
            centers = (464, 640, 816)
            for target in centers:
                frame = cairo.ImageSurface(cairo.FORMAT_RGB24, 1280, 800)
                cr = cairo.Context(frame)
                cr.set_source_rgb(.9, .9, .9)
                for center in centers:
                    width = 92 if center == target else 113
                    cr.rectangle(center - width // 2, 220, width, 10)
                    cr.fill()
                frame.write_to_png(str(path))
                self.assertEqual(kde_target(path), (target, 160))
                self.assertFalse(pointed(path, (target, 160)))
                cr.set_source_rgb(.08, .08, .08)
                cr.rectangle(target - 64, 122, 128, 78)
                cr.fill()
                frame.write_to_png(str(path))
                self.assertTrue(pointed(path, (target, 160)))
                with self.assertRaises(ValueError):
                    pointed(path, (next(x for x in centers if x != target), 160))

    def test_menu_colors_require_both_sidebar_regions_and_toolbar(self):
        import cairo
        from tools.desktop_session.display import device_colors
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "devices.png"
            frame = cairo.ImageSurface(cairo.FORMAT_RGB24, 1280, 800)
            cr = cairo.Context(frame)
            x, y, width, height = bounds = (144, 36, 992, 760)
            for color, left, top, w, h in ((0xfaf7fa, x, y, width, height),
                                          (0xeae4e9, x, y, 280, height),
                                          (0xf9f4f7, x, y + 42, width, 40)):
                cr.set_source_rgb(*(((color >> shift) & 255) / 255 for shift in (16, 8, 0)))
                cr.rectangle(left, top, w, h)
                cr.fill()
            frame.write_to_png(str(path))
            self.assertTrue(device_colors(path, bounds)["matchesSoft"])
            for left, top in ((x, y + 140), (x, y + 550), (x + 700, y + 40), (x + 700, y + 580)):
                cr.push_group()
                cr.set_source_rgb(1, 1, 1)
                cr.rectangle(left, top, 170, 100)
                cr.fill()
                pattern = cr.pop_group()
                altered = cairo.ImageSurface.create_from_png(str(path))
                edit = cairo.Context(altered)
                edit.set_source(pattern)
                edit.paint()
                replaced = path.with_name("replaced.png")
                altered.write_to_png(str(replaced))
                self.assertFalse(device_colors(replaced, bounds)["matchesSoft"])

    def test_wallpaper_and_exited_console_are_not_device_windows(self):
        import cairo
        from tools.desktop_session.display import window_sample
        with tempfile.TemporaryDirectory() as tmp:
            frame = cairo.ImageSurface(cairo.FORMAT_RGB24, 1280, 800)
            painter = cairo.Context(frame)
            path = Path(tmp) / "frame.png"

            def block(x, y, width, height, rgb):
                painter.set_source_rgb(*(v / 255 for v in rgb))
                painter.rectangle(x, y, width, height)
                painter.fill()

            block(0, 0, 1280, 800, (5, 51, 127))
            frame.write_to_png(str(path))
            self.assertIsNone(window_sample(path))
            for x, y in ((274, 136), (324, 186)):
                block(x, y, 732, 556, (28, 28, 31))
                block(x, y, 732, 48, (53, 48, 54))
                block(x + 10, y + 22, 160, 10, (240, 240, 240))
                block(x, y + 524, 732, 32, (72, 12, 34))
            frame.write_to_png(str(path))
            self.assertIsNone(window_sample(path))

    def test_uniform_basic_still_needs_content_in_both_regions(self):
        import cairo
        from tools.desktop_session.display import window_sample
        with tempfile.TemporaryDirectory() as tmp:
            frame = cairo.ImageSurface(cairo.FORMAT_RGB24, 1280, 800)
            painter = cairo.Context(frame)
            path = Path(tmp) / "frame.png"
            for left, right in ((True, False), (False, True), (True, True)):
                painter.set_source_rgb(.98, .98, .98)
                painter.paint()
                painter.set_source_rgb(.25, .25, .25)
                if left:
                    painter.rectangle(240, 240, 90, 20)
                if right:
                    painter.rectangle(560, 326, 90, 20)
                painter.fill()
                frame.write_to_png(str(path))
                self.assertEqual(bool(window_sample(path)), left and right)

    def test_wait_for_stable_window(self):
        from tools.desktop_session.display import steady
        self.assertFalse(steady(None, [1]))
        self.assertFalse(steady([1], None))
        self.assertFalse(steady([1] * 100, [1] * 99 + [2]))
        self.assertTrue(steady([1] * 101, [1] * 100 + [2]))

    @patch("tools.desktop_session.host.device_colors", return_value=dict(matchesSoft=False))
    @patch("tools.desktop_session.host.window_sample", return_value=[1])
    def test_audit_checks_raw_images_and_logout(self, _sample, _colors):
        with tempfile.TemporaryDirectory() as tmp, patch("tools.desktop_session.host.kde_target"):
            path = Path(tmp)
            (path / "guest.cpio").write_bytes(b"guest")
            write(path / "plan.json", dict(kernel="K", mode="smoke", order=schedule("smoke"),
                                          image=digest(path / "guest.cpio"), commit="abc"))
            events = [dict(kind="boot", kernel="K", mode="smoke"),
                      dict(kind="start", phase="smoke", account="fresh", index=0),
                      dict(kind="request", index=0, action="menu"),
                      dict(kind="request", index=0, action="window"),
                      dict(kind="session", index=0, data=sample("smoke")[0]),
                      dict(kind="logout", index=0, retained=False, session="1"),
                      dict(kind="done", count=1)]
            def log():
                (path / "serial.log").write_text("".join(PREFIX + json.dumps(e) + "\n" for e in events))
            log()
            images = {}
            for name in ("00-menu.png", "00-window.png"):
                (path / name).write_text(name)
                images[name] = digest(path / name)
            write(path / "images.json", images)
            self.assertEqual(verify(path)["status"], "captured")
            (path / "00-window.png").write_text("changed")
            with self.assertRaisesRegex(ValueError, "原图"):
                verify(path)
            events.pop(-2)
            log()
            with self.assertRaisesRegex(ValueError, "不完整"):
                verify(path)

    @patch("tools.desktop_session.host.pointed", return_value=True)
    @patch("tools.desktop_session.host.window_sample", return_value=[1])
    @patch("tools.desktop_session.host.kde_target", return_value=(816, 160))
    def test_quick_window_conflict_keeps_later_sessions_in_failed_report(self, *_mocks):
        records = sample("rapid")
        records[1]["menu"]["plugins"] = []
        records[1]["dbus"]["env"] = expected_env("existing", False)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "guest.cpio"
            image.write_bytes(b"guest")
            write(root / "plan.json", dict(kernel="K", mode="rapid", order=schedule("rapid"),
                                           image=digest(image), commit="abc", foreground=4))
            events = [dict(kind="boot", mode="rapid", kernel="K")]
            images = {}
            for index, record in enumerate(records):
                events.append(dict(kind="start", index=index, account=record["account"], phase=record["phase"]))
                if "menu" in record:
                    for action in ("menu", "window"):
                        events.append(dict(kind="request", index=index, action=action))
                    for label in ("menu", "point", "window"):
                        name = f"{index:02}-{label}.png"
                        (root / name).write_text(name)
                        images[name] = digest(root / name)
                events.append(dict(kind="session", index=index, data=record))
                events.append(dict(kind="logout", index=index, session=record["session"]["Id"],
                                   retained=record["phase"] in ("apply", "active")))
            events.append(dict(kind="done", count=len(records)))
            write(root / "images.json", images)
            (root / "serial.log").write_text("".join(PREFIX + json.dumps(e) + "\n" for e in events))
            colors = [dict(matchesSoft=active, measured={"bar": active}) for active in (False, True, False, False)]
            with patch("tools.desktop_session.host.device_colors", side_effect=colors), \
                    self.assertRaisesRegex(ValueError, "设备页"):
                verify(root)
            result = json.loads((root / "results.json").read_text())
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["records"], records)
            self.assertEqual(result["images"], images)
            self.assertEqual(result["colors"]["01-window.png"]["verdict"], "conflict")
            self.assertEqual(result["colors"]["04-window.png"]["verdict"], "restored")
            self.assertEqual([item["source"] for item in result["conflicts"]], ["dbus", "menu"])
            self.assertEqual(result["conflicts"][-1]["keys"], ["plugins", "colors"])
