# SPDX-License-Identifier: GPL-3.0-or-later
"""只检验多入口判据，手工记录不能充当实窗证据。"""
from copy import deepcopy
import json
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, call, patch

from themebridge import qt_login
from tools.desktop_session.app_display import hover_position, interact
from tools.desktop_session.app_plan import (DESKTOP, MIME, PERSONAL, PHASES, ROUTES, TARGETS,
                                             invocation, personal_evidence, valid_action)
from tools.desktop_session.app_review import raw_windows, review_instance, review_requests, review_switches
from tools.desktop_session.protocol import FRAMEWORKS, digest, expected_env, schedule, write
from tools.takeover.contract import SOURCE
from tools.takeover.applications import APPS, ENTRIES, compatible, expected_css


GENERATOR = Path("/usr/lib/systemd/user-environment-generators/30-systemd-environment-d-generator")


def example(app="nautilus", entry="terminal", phase="soft"):
    active = phase in PHASES["active"]
    env = expected_env("fresh", active)
    libraries, plugins, title = {
        "nautilus": (["libgtk-4.so", "libadwaita-1.so"], ["gtk4"], "archive"),
        "qbittorrent": (["libQt6Widgets.so"], ["widgets"], "qBittorrent"),
        "kdeconnect-app": (["libQt6Widgets.so", "libQt6Quick.so"], ["kirigami", "quick", "widgets"], "KDE Connect"),
    }[app]
    proc = dict(pid=31, ticks=143, parent=30, exe=app,
                env=dict(env, GTK_THEME=None, QML2_IMPORT_PATH="" if active else None),
                libraries=libraries, plugins=plugins if active else [])
    if app == "nautilus":
        proc["owner"] = proc["pid"]
    frame = [120, 70, 900, 640]
    first = dict(pid=31, focused=True, hidden=False, mapped=True, overview=False, client=0, sequence=4,
                 frame=frame, title=title, wmClass=app, appId=DESKTOP[app], since=1600000,
                 stamp=2800000, cursor=[640, 160], windows=[[4, title]])
    gtk = TARGETS.get(phase, "Adwaita")
    row = dict(application=app, entry=entry, phase=phase, hz=100, before=first, owned=False,
               middle=dict(first, stamp=3500000, cursor=[12, 12]),
               after=dict(first, stamp=4000000, cursor=list(hover_position(app, frame))),
               command=invocation("fresh", app, entry), gtk=gtk, last=deepcopy(proc),
               start=1000000, exited=4500000, prior=[], remaining=[], **proc,
               css=expected_css(phase) if active and app == "nautilus" else [])
    if entry == "dbus":
        row["output"] = "()"
    if entry == "terminal":
        row["start"] = 100000
        view = dict(pid=29, sequence=3, appId="org.gnome.Console.desktop", client=0, focused=True,
                    hidden=False, mapped=True, overview=False, since=240000, stamp=1340000)
        row["terminal"] = dict(exe="bash", pid=30, ticks=32, tty="/dev/pts/2", elapsed=1.25, env=env,
                               parent=29, console=dict(pid=29, exe="kgx", ticks=19),
                               view=view, dispatched=1350000)
    if entry == "file":
        row.update(returncode=0, association=DESKTOP[app], mime=MIME[app])
        if app == "qbittorrent":
            row["dialog"] = dict(first, title="Test.pdf", sequence=3, stamp=2660000)
            row["cancel"] = dict(row["dialog"], stamp=2700000)
    return row


class AppSessions(unittest.TestCase):
    def test_switch_and_persist_personal_theme(self):
        env = expected_env("fresh", True)
        switches = {}
        for style in ("standard", PERSONAL):
            changes = dict(operation="apply", style=style, target=TARGETS[style], login_changed=False,
                           activation="unchanged", issues=[])
            switches[style] = dict(review=dict(changes, needs_confirmation=False),
                                   output=dict(changes, status="configured", configured_frameworks=FRAMEWORKS),
                                   activation="unchanged", userManager=env)
        with tempfile.TemporaryDirectory() as folder:
            saved = Path(folder) / SOURCE.name
            saved.write_text(json.dumps(json.loads(SOURCE.read_text()), ensure_ascii=False, separators=(",", ":")))
            evidence = personal_evidence(SOURCE, saved)
            self.assertEqual(evidence, dict(source=digest(SOURCE), saved=digest(saved)))
            saved.write_text("{}")
            with self.assertRaisesRegex(ValueError, "个人主题"):
                personal_evidence(SOURCE, saved)
            saved.unlink()
            saved.symlink_to(SOURCE)
            with self.assertRaisesRegex(ValueError, "个人主题"):
                personal_evidence(SOURCE, saved)
        record = dict(account="fresh", phase="active", userManager=env, switches=switches,
                      imported=evidence, retained=evidence)
        review_switches(record)
        review_switches(dict(phase="restored", retained=evidence))
        for change in (dict(imported=None), dict(retained={}), dict(switches={"standard": switches["standard"]}),
                       dict(userManager=expected_env("fresh", False)), dict(phase="restored", retained=None)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                review_switches(record | change)
        for wrong in (dict(target=TARGETS["soft"]), dict(style="enhanced"), dict(login_changed=True)):
            altered = deepcopy(record)
            altered["switches"][PERSONAL]["review"].update(wrong)
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                review_switches(altered)

    def test_leave_hover_before_exiting_each_route(self):
        for app, entry in ROUTES:
            with self.subTest(app=app, entry=entry), patch("tools.desktop_session.app_display.time.sleep"):
                screen = Mock()
                request = dict(application=app, entry=entry, operation="exit", phase="before")
                action = f"before-{app}-{entry}-exit"
                with self.assertRaises(ValueError):
                    interact(screen, 0, action + "-other", request)
                self.assertEqual(screen.mock_calls, [])
                self.assertEqual(interact(screen, 0, action, request), ())
                keys = ("alt", "f4") if app == "kdeconnect-app" else ("ctrl", "q")
                self.assertEqual(screen.mock_calls, [
                    call.move(12, 12),
                    call.send("send-key", keys=[dict(type="qcode", data=k) for k in keys], **{"hold-time": 80}),
                ])

    def test_all_routes_and_accounts(self):
        self.assertEqual(set(ROUTES), {(app, entry) for app in APPS for entry in ENTRIES if compatible(app, entry)})
        self.assertEqual(len(ROUTES), 9)
        self.assertEqual(len({(account, stage, app, route) for account, session in schedule("apps")
                              for stage in PHASES[session] for app, route in ROUTES}), 108)
        self.assertEqual(DESKTOP, {k: v.desktop + ".desktop" for k, v in APPS.items()})
        for group in PHASES.values():
            for phase in group:
                for app, entry in ROUTES:
                    with self.subTest(phase=phase, app=app, entry=entry):
                        self.assertFalse(review_instance(example(app, entry, phase), "fresh"))

    def test_smoke_does_not_include_restored_or_existing(self):
        self.assertEqual(schedule("apps-smoke"), [("fresh", "apply"), ("fresh", "active")])
        self.assertEqual(sum(len(PHASES[phase]) * len(ROUTES) for _, phase in schedule("apps-smoke")), 45)
        self.assertNotEqual(schedule("apps-smoke"), schedule("apps"))

    def test_reject_unknown_actions_and_routes(self):
        valid = dict(application="qbittorrent", phase="before", entry="menu", operation="main")
        action = "before-qbittorrent-menu-main"
        valid_action(0, action, valid)
        for i, name in ((1, action), (True, action), (-1, action), (0, "../" + action), (0, action + ".png")):
            with self.assertRaises(ValueError):
                valid_action(i, name, valid)
        for op in ("dialog", "folder", "retry", "cycle", "cancel", "../main", "run"):
            with self.assertRaises(ValueError):
                valid_action(0, "before-qbittorrent-menu-" + op, dict(valid, operation=op))

    def test_new_foreground_and_exit(self):
        for change in (dict(prior=[31]), dict(remaining=[31]), dict(start=1800000), dict(exited=3999999),
                       dict(command=["themebridge", "run", "nautilus"]), dict(owned=True), dict(last={})):
            with self.subTest(change=change), self.assertRaises(ValueError):
                review_instance(dict(example(), **change), "fresh")
        for key, value in (("overview", True), ("hidden", True), ("mapped", False), ("sequence", 5), ("client", 1),
                           ("frame", [0, 0, 1440, 900]), ("since", 0), ("title", "Home"),
                           ("appId", DESKTOP["qbittorrent"]), ("focused", False), ("pid", 32),
                           ("cursor", [0, 0])):
            with self.subTest(key=key), self.assertRaises(ValueError):
                row = example()
                row["after"][key] = value
                review_instance(row, "fresh")

    def test_terminal_must_be_interactive_and_parent_of_app(self):
        for change in (dict(exe="kgx"), dict(tty="/dev/null"), dict(pid=19), dict(ticks=500)):
            with self.assertRaises(ValueError):
                row = example()
                row["terminal"].update(change)
                review_instance(row, "fresh")

    def test_console_must_be_in_front_before_starting_the_target(self):
        for change in (dict(pid=22), dict(appId=DESKTOP["nautilus"]), dict(overview=True),
                       dict(mapped=False), dict(focused=False), dict(hidden=True), dict(client=1),
                       dict(since=90000), dict(since=400000), dict(stamp=1400000), dict(sequence=0)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                row = example()
                row["terminal"]["view"].update(change)
                review_instance(row, "fresh")

    def test_console_record_cannot_be_reused_or_detached_from_bash(self):
        for change in (dict(dispatched=1500000), dict(dispatched=1300000), dict(parent=99),
                       dict(console=dict(pid=29, exe="bash", ticks=19)),
                       dict(console=dict(pid=29, exe="kgx", ticks=33)), dict(view=None)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                row = example()
                row["terminal"].update(change)
                review_instance(row, "fresh")
        row = example()
        row["terminal"].pop("view")
        with self.assertRaises(ValueError):
            review_instance(row, "fresh")
        row = example()
        row["terminal"]["dispatched"] = 3400000
        row.update(ticks=345, exited=6500000)
        row["last"]["ticks"] = 345
        for name in ("before", "middle", "after"):
            row[name]["since"] += 2000000
            row[name]["stamp"] += 2000000
        with self.assertRaises(ValueError):
            review_instance(row, "fresh")

    def test_file_needs_association_and_cancel(self):
        row = example("qbittorrent", "file")
        for change in (dict(mime=MIME["nautilus"]), dict(returncode=1),
                       dict(association=DESKTOP["nautilus"]), dict(dialog=row["before"])):
            with self.assertRaises(ValueError):
                review_instance(dict(row, **change), "fresh")

    def test_dialog_must_refer_to_same_torrent_and_window_pair(self):
        for change in (dict(title="other.pdf"), dict(windows=[]), dict(pid=74)):
            with self.assertRaises(ValueError):
                row = example("qbittorrent", "file")
                row["dialog"].update(change)
                review_instance(row, "fresh")
        row = example("qbittorrent", "file")
        row["cancel"]["sequence"] = 99
        with self.assertRaises(ValueError):
            review_instance(row, "fresh")

    def test_sibling_tooltip_is_not_a_change_of_focus(self):
        row = example("qbittorrent", "menu")
        row["after"]["windows"] = [[4, "qBittorrent"], [5, None]]
        self.assertEqual(review_instance(row, "fresh"), [])
        row["after"]["since"] += 1
        with self.assertRaises(ValueError):
            review_instance(row, "fresh")

    def test_search_and_wrong_hover_are_not_the_expected_folder(self):
        for change in (dict(cursor=[350, 399]), dict(title="Search for archive")):
            row = example("nautilus", "menu")
            row["after"].update(change)
            if "title" in change:
                row["before"].update(change)
                row["middle"].update(change)
            with self.assertRaises(ValueError):
                review_instance(row, "fresh")

    def test_bus_needs_new_owner_and_folder(self):
        row = example("nautilus", "dbus")
        for change in (dict(output=""), dict(owned=True), dict(command=["nautilus"])):
            with self.assertRaises(ValueError):
                review_instance(dict(row, **change), "fresh")
        row["owner"] = row["last"]["owner"] = 33
        with self.assertRaises(ValueError):
            review_instance(row, "fresh")

    def test_env_css_and_plugin_conflicts(self):
        row = example()
        row["plugins"] = row["last"]["plugins"] = []
        self.assertEqual(review_instance(row, "fresh"), ["plugins"])
        row = example()
        row["env"]["GIO_EXTRA_MODULES"] = row["last"]["env"]["GIO_EXTRA_MODULES"] = "/old"
        self.assertEqual(review_instance(row, "fresh"), ["environment"])
        row = example()
        row["css"].remove("relaxed.css")
        self.assertEqual(review_instance(row, "fresh"), ["css"])
        row = example("kdeconnect-app", "terminal")
        row["plugins"] = row["last"]["plugins"] = ["widgets"]
        self.assertEqual(review_instance(row, "fresh"), ["plugins"])
        row = example("qbittorrent", "terminal")
        row["env"]["QT_STYLE_OVERRIDE"] = row["last"]["env"]["QT_STYLE_OVERRIDE"] = "Fusion"
        self.assertEqual(review_instance(row, "fresh"), ["environment"])

    def test_legacy_import_key_follows_login_template_and_is_removed_on_restore(self):
        for user in ("fresh", "existing"):
            for phase, value in (("before", None), *((k, "") for k in TARGETS), ("restored", None)):
                with self.subTest(user=user, phase=phase):
                    row = example("kdeconnect-app", "menu", phase)
                    env = expected_env(user, phase in TARGETS)
                    actual = dict(env, GTK_THEME=None, QML2_IMPORT_PATH=value)
                    row["env"] = row["last"]["env"] = actual
                    self.assertEqual(review_instance(row, user), [])
                    for wrong in ("/home/existing/other", None if value == "" else ""):
                        actual["QML2_IMPORT_PATH"] = wrong
                        self.assertEqual(review_instance(row, user), ["environment"])
                    actual["QML2_IMPORT_PATH"] = value
                    actual["GTK_THEME"] = ""
                    self.assertEqual(review_instance(row, user), ["environment"])
                    del actual["QML2_IMPORT_PATH"]
                    actual["GTK_THEME"] = None
                    self.assertEqual(review_instance(row, user), ["environment"])

    @unittest.skipUnless(GENERATOR.is_file(), "需要 systemd 登录环境生成器")
    def test_login_generator_expands_the_conditional_import_for_both_accounts(self):
        for user in ("fresh", "existing"):
            with self.subTest(user=user), tempfile.TemporaryDirectory() as directory:
                config = Path(directory) / "config"
                files = config / "environment.d"
                files.mkdir(parents=True)
                original = expected_env(user, False)
                if user == "existing":
                    (files / "80-user.conf").write_text("".join(
                        f'{k}="{v}"\n' for k, v in original.items() if v is not None))
                path, text = qt_login.managed_login(
                    config, dict(qt_login=qt_login.LOGIN_FILE, bundle="/opt/tb/build/bundle"))
                env = dict(HOME=directory, XDG_CONFIG_HOME=str(config), DBUS_SESSION_BUS_ADDRESS="disabled:",
                           GSETTINGS_BACKEND="memory")
                for phase in ("before", "active", "restored"):
                    if phase == "active":
                        path.write_text(text)
                    if phase == "restored":
                        path.unlink()
                    output = subprocess.check_output([GENERATOR], text=True, env=env, timeout=5)
                    actual = dict(line.split("=", 1) for line in shlex.split(output) if line.startswith("QML"))
                    self.assertEqual(actual.get("QML2_IMPORT_PATH"), "" if phase == "active" else None)
                    self.assertEqual(actual.get("QML_IMPORT_PATH"),
                                     expected_env(user, phase == "active")["QML_IMPORT_PATH"])

    def test_menu_locates_the_same_highlighted_result_before_the_window(self):
        import cairo
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder)
            row = example("qbittorrent", "menu")
            row["before"]["pointer"] = [640, 160]
            requests = []
            prefix = "soft-qbittorrent-menu-"
            for op, key in (("menu", None), ("main", "before"), ("active", "middle"), ("exit", "after")):
                data = dict(application="qbittorrent", entry="menu", phase="soft", operation=op)
                if key:
                    data["view"] = row[key]
                requests.append(dict(kind="request", index=1, action=prefix + op, app=data))
            for op in ("main", "active"):
                (dest / f"01-{prefix}{op}.png").write_bytes(op.encode())
            frame = cairo.ImageSurface(cairo.FORMAT_RGB24, 1280, 800)
            cr = cairo.Context(frame)
            cr.set_source_rgb(1, 1, 1)
            cr.rectangle(604, 216, 73, 8)
            cr.fill()
            frame.write_to_png(str(dest / f"01-{prefix}menu.png"))
            point = dest / f"01-{prefix}point.png"
            frame.write_to_png(str(point))
            with self.assertRaisesRegex(ValueError, "搜索高亮"):
                review_requests(1, row, requests.copy(), dest, {})
            cr.set_source_rgb(.12, .12, .12)
            cr.rectangle(565, 136, 150, 48)
            cr.fill()
            frame.write_to_png(str(point))
            images = {}
            review_requests(1, row, requests.copy(), dest, images)
            self.assertEqual(len(images), 4)
            row["before"]["pointer"] = [644, 160]
            with self.assertRaisesRegex(ValueError, "实际指针"):
                review_requests(1, row, requests.copy(), dest, {})

    def test_trace_requires_both_frames_and_actual_exit(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder)
            row = example()
            requests = []
            for op, key in (("main", "before"), ("active", "middle"), ("exit", "after")):
                name = "soft-nautilus-terminal-" + op
                requests.append(dict(kind="request", index=1, action=name, app=dict(
                    application="nautilus", entry="terminal", phase="soft", operation=op, view=row[key])))
                if op != "exit":
                    (dest / f"01-{name}.png").write_bytes(op.encode())
            images = {}
            review_requests(1, row, requests.copy(), dest, images)
            self.assertEqual(len(images), 2)
            for bad in (requests[1:], requests[:-1], requests[::-1]):
                with self.assertRaises(ValueError):
                    review_requests(1, row, bad, dest, {})

    def test_image_replacement_despite_new_manifest_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder)
            action = "before-nautilus-terminal-main"
            path = dest / f"00-{action}.png"
            path.write_bytes(b"original")
            events = [{}, dict(kind="start", index=0, account="fresh", phase="apply"),
                      dict(kind="request", index=0, action=action, app=dict(
                          application="nautilus", entry="terminal", phase="before", operation="main")),
                      dict(kind="captured", index=0, action=action, hashes={path.name: digest(path)})]
            path.write_bytes(b"replacement")
            write(dest / "images.json", {path.name: digest(path)})
            with self.assertRaisesRegex(ValueError, "串口确认"):
                raw_windows(dest, events)
