# SPDX-License-Identifier: GPL-3.0-or-later
"""桌面采集必须区分登录、入口和目标实例。这里只核对判据，不模拟成实窗证据。"""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.desktop_session.host import choose_login, command, verify
from tools.desktop_session.protocol import (
    FRAMEWORKS, GUEST, PREFIX, digest, expected_env, guard, schedule, validate_sessions, write,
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
                   userManager=expected_env(user, active))
        if phase == "apply":
            row.update(entry="ThemeBridge-soft-pink", confirmed=user == "existing")
        if phase in ("active", "restored", "smoke"):
            plugins = ["kirigami", "quick", "widgets"] if active else []
            observed = dict(pid=1000 + index, focused=True, hidden=False, overview=False,
                            appId="org.kde.kdeconnect.app.desktop", sequence=7, frame=[100, 70, 930, 670], since=900, stamp=2000000)
            row["menu"] = dict(pid=1000 + index, ticks=100 + index, exe="kdeconnect-app", plugins=plugins,
                               before=observed, after=dict(observed, stamp=3400000))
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
