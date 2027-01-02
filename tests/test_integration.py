# SPDX-License-Identifier: GPL-3.0-or-later
"""在临时用户目录中测试桌面集成、迁移和 GNOME 设置。"""
from copy import deepcopy
import json
from itertools import product
import os
import re
import select
import shutil
import subprocess
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


OLD_IMPORT = '@import url("../../.local/share/themes/adw-gtk3/gtk-4.0/accent-widgets.css");'


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {
            "HOME": str(home), "GSETTINGS_BACKEND": "memory",
            **{f"XDG_{k}_HOME": str(home / k.lower()) for k in ("DATA", "CONFIG", "STATE", "CACHE")},
        }))
        self.enterContext(patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]), *sys.path]))
        from themebridge import APP_ID, core, integration
        from themebridge.custom_gtk import OVERLAY_TEMPLATES
        from themebridge.engines import GTK3_MODULE, GTK4_LOADER, GTK4_MODULE, REGISTRY

        # GIO caches its first backend process-wide. Refuse to touch a non-memory
        # backend even if another suite initialized GIO before this one.
        self.assertEqual(core.Gio.SettingsBackend.get_default().__gtype__.name,
                         "GMemorySettingsBackend")
        self.integration = integration
        self.core = core
        self.desktop = core.Desktop()
        self.addCleanup(self.desktop.write, self.desktop.explicit())
        self.addCleanup(self.desktop.a11y.reset, "high-contrast")
        self.app = integration.DesktopIntegration(self.desktop)
        self.public = self.app.data / "themes"
        self.launcher = self.app.data / "applications" / (APP_ID + ".desktop")
        self.assertEqual(self.app.data, home / "data")
        self.assertEqual(self.app.config, home / "config")
        self.bundle = home / "fixture"
        self.enterContext(patch.object(integration, "BUNDLE", self.bundle))
        self.enterContext(patch.object(integration, "ROOT", self.bundle))
        self.put(self.bundle / "tokens.json", json.dumps(core.TOKENS))
        shutil.copytree(core.ROOT / "builtins", self.bundle / "builtins")
        for path in REGISTRY["quick"].paths(self.bundle, ""):
            self.put(path)
        for module in (GTK3_MODULE, GTK4_MODULE, GTK4_LOADER):
            self.put(self.bundle / module)
        self.put(self.bundle / "bin/themebridge")
        (self.bundle / "bin/themebridge").chmod(0o755)
        self.put(self.bundle / "assets" / (APP_ID + ".svg"))
        for style, accent, dark in product(core.STYLES, core.ACCENTS, (False, True)):
            files = core.components(self.bundle, accent, dark, style)
            for path in files.values():
                self.put(path)
            for framework in ("gtk3", "gtk4"):
                self.put(files[framework].parent / "gtk-dark.css")
                self.put(files[framework].parent / "navigation.ini")
            for name in ("accent-widgets.css", "libadwaita.css", "libadwaita-tweaks.css", "tokens.css",
                         *OVERLAY_TEMPLATES):
                self.put(files["gtk4"].parent / name)

    @staticmethod
    def put(path, text="fixture"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())

    def snapshot(self):
        # Include contents, file modes, link destinations and explicit settings.
        files = {}
        for root in (self.app.data, self.app.config):
            for path in root.rglob("*"):
                if path.is_symlink():
                    files[path] = path.readlink()
                elif path.is_file():
                    files[path] = (path.read_bytes(), path.stat().st_mode)
        return self.desktop.explicit(), files

    def add_personal_theme(self):
        self.addCleanup(self.core.CATALOG.refresh, deepcopy(self.core.CATALOG))
        style = self.core.import_theme(self.core.ROOT / "examples/harbor.tbtheme")
        self.put(self.bundle / self.core.IMPORT_MARKER, "ThemeBridge\n")
        for tone, dark in product(self.core.ACCENTS, (False, True)):
            source = self.core.gtk_template(self.bundle, tone, dark, style)
            self.put(source / "index.theme", source.name)
        self.cache = Path(os.environ["XDG_CACHE_HOME"]) / "themebridge/variants"
        return style

    def assert_entry_readable(self, name):
        link = self.public / name
        source = self.app.runtime if name.startswith("ThemeBridge-user-") else self.integration.BUNDLE
        self.assertEqual(link.readlink(), source / "themes" / name)
        for toolkit in ("gtk-3.0", "gtk-4.0"):
            self.assertTrue((link / toolkit / "gtk.css").read_bytes())

    def assert_single_entry(self):
        state = self.app.state()
        name = self.desktop.current()["gtk-theme"]
        self.assertEqual(state["last"], {"gtk-theme": name})
        self.assertEqual(state["themes"], [name])
        self.assertEqual(list(self.public.iterdir()), [self.public / name])
        self.assert_entry_readable(name)

    def create_multi_entry(self, personal=None):
        """复现旧版 v1 集成，个人资源在同步切到内置变体后仍保留。"""
        state = self.app.state()
        names = list(self.core.THEMES)
        if personal:
            names.extend(self.core.theme_name(tone, dark, personal)
                         for tone, dark in product(self.core.ACCENTS, (False, True)))
        self.assertEqual(len(names), 72 if personal else 54)
        for name in names:
            if name not in state["themes"]:
                root = self.app.runtime if name.startswith("ThemeBridge-user-") else self.bundle
                (self.public / name).symlink_to(root / "themes" / name)
            self.assert_entry_readable(name)
        self.put(self.app.marker, json.dumps(state | {"themes": names}))

    def test_personal_recolor_and_return_reuse_all_resources(self):
        style = self.add_personal_theme()
        self.desktop.write({"accent-color": "teal", "color-scheme": "prefer-light"})
        before = self.snapshot()
        with patch.object(self.integration, "prepare_theme", wraps=self.core.prepare_theme) as render:
            self.app.apply(style=style)
            self.assert_single_entry()
            self.assertEqual(render.call_count, 18)
            files = self.app.state()["files"]
            self.assertEqual(len(list((self.app.runtime / "themes").iterdir())), 18)
            self.assertFalse(self.cache.exists())
            colors = {"accent-color": "red", "color-scheme": "prefer-dark"}
            self.desktop.write(colors)
            self.app.apply(style=style)
            self.assert_single_entry()
            self.assertEqual(self.desktop.current()["gtk-theme"], self.core.theme_name("red", True, style))
            self.assertTrue(self.app.autostart.is_file())
            self.app.apply(style="soft")
            self.assert_single_entry()
            self.assertEqual(list(self.app.runtime.iterdir()), [self.app.marker])
            self.assertEqual(len(list(self.cache.iterdir())), 1)
            self.app.apply(style=style)
            self.assert_single_entry()
            self.assertEqual(self.integration.manifest(self.app.runtime), files)
            self.assertEqual(render.call_count, 18)
            self.assertTrue(self.app.restore())
            self.assertEqual(self.snapshot(), (before[0] | colors, before[1]))
            self.app.apply(style=style)
            self.assertEqual(render.call_count, 18)
            self.assertTrue(self.app.restore())
            self.assertEqual(self.snapshot(), (before[0] | colors, before[1]))

    def test_personal_cache_upgrade_and_missing_entry(self):
        style = self.add_personal_theme()
        before = self.snapshot()
        self.app.apply(style=style)
        record = self.app.state()
        del record["resources"]
        self.put(self.app.marker, json.dumps(record))
        with patch.object(self.integration, "prepare_theme", wraps=self.core.prepare_theme) as render:
            self.app.apply(style=style)
            self.assertEqual(render.call_count, 18)
            self.assertEqual(self.app.state()["before"], record["before"])
            self.app.apply(style="standard")
            shutil.rmtree(self.cache)
            self.app.apply(style=style)
            self.assertEqual(render.call_count, 36)
        self.assertTrue(self.app.restore())
        self.assertEqual(self.snapshot(), before)

    def test_sync_between_builtin_and_deployed_personal_preserves_resources(self):
        style = self.add_personal_theme()
        self.desktop.write({"accent-color": "red", "color-scheme": "prefer-dark"})
        before = self.snapshot()
        self.app.apply(style=style)
        stamp = self.app.state()["resources"]
        with patch.object(self.integration, "prepare_theme", side_effect=AssertionError):
            for variant in ("soft", style, "standard"):
                self.create_multi_entry(style)
                self.desktop.write({"gtk-theme": self.core.theme_name("red", True, variant)})
                self.assertTrue(self.app.sync())
                self.assert_single_entry()
                self.assertFalse(self.app.sync())
                self.assertEqual(self.app.state()["resources"], stamp)
                self.assertEqual(self.integration.manifest(self.app.runtime), self.app.state()["files"])
                self.assertEqual(self.app.css.read_text(), self.app.css_block(variant))
            self.app.apply(style="standard")
            self.app.apply(style=style)
        self.assertTrue(self.app.restore())
        self.assertEqual(self.snapshot(), before)

    def test_personal_resources_require_current_profile_templates_and_engine(self):
        style = self.add_personal_theme()
        self.app.apply(style=style)
        self.app.apply(style="standard")
        source = self.core.gtk_template(self.bundle, "slate", True, style)
        sheet = source / "gtk-4.0/libadwaita.css"
        target = self.app.runtime / "themes" / self.core.theme_name("slate", True, style)
        engine = self.core.components(self.bundle, "blue", False)["qt5"]
        with patch.object(self.integration, "prepare_theme", wraps=self.core.prepare_theme) as render:
            # 即使文件大小、修改时间没变，也要识别新内容。
            for path in (sheet, engine):
                info = path.stat()
                self.put(path, "changed")
                os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
                self.app.apply(style=style)
                self.assertEqual(render.call_count, 18)
                render.reset_mock()
                self.assertEqual((target / "gtk-4.0/libadwaita.css").read_text(), "changed")
            theme = self.core.theme_folder() / "harbor.tbtheme"
            self.put(theme, theme.read_text().replace("#10272e", "#142536"))
            with self.assertRaisesRegex(RuntimeError, "个人主题已更改"):
                self.app.apply(style=style)
            self.core.reload_themes()
            self.app.apply(style=style)
            self.assertEqual(render.call_count, 18)
            self.assertIn("#142536", (target / "gtk-4.0/tokens.css").read_text())
            self.assertIn("#142536", (target / "themebridge.json").read_text())
            before = self.snapshot()
            sheet.unlink()
            with self.assertRaisesRegex(RuntimeError, "缺少"):
                self.app.apply(style=style)
            self.assertEqual(self.snapshot(), before)
            sheet.symlink_to(engine)
            with self.assertRaisesRegex(RuntimeError, "符号链接"):
                self.app.apply(style=style)
            self.assertEqual(self.snapshot(), before)

    def test_navigation_upgrade_invalidates_live_and_cached_personal_resources(self):
        from themebridge import theme_cache
        from themebridge.engines import GTK3_MODULE, GTK4_MODULE, GTK4_LOADER

        style = self.add_personal_theme()
        before = self.snapshot()
        # 隔离生成器的源码指纹，不改运行中加载的模块或项目文件。
        sources = self.bundle / "renderer"
        sources.mkdir()
        for path in Path(theme_cache.__file__).parent.glob("*.py"):
            shutil.copyfile(path, sources / path.name)
        with patch.object(theme_cache, "__file__", str(sources / "theme_cache.py")):
            self.app.apply(style=style)
            current = self.app.state()["resources"]
            with patch.object(self.integration, "prepare_theme", wraps=self.core.prepare_theme) as render:
                self.app.apply(style=style)
                render.assert_not_called()
                for name, leave in (("gtk_settings_css.py", False), ("navigation_runtime.py", True)):
                    if leave:
                        self.app.apply(style="standard")
                    source = sources / name
                    source.write_bytes(source.read_bytes() + b"\n# v2\n")
                    self.app.apply(style=style)
                    self.assertEqual(render.call_count, 18, name)
                    render.reset_mock()
                    self.assertNotEqual(self.app.state()["resources"], current)
                    current = self.app.state()["resources"]
                    self.assert_single_entry()
            profile = self.app.state()["selection"]["profile"]
            for path in (sources / "gtk_navigation_css.py", sources / "navigation_states.py",
                         self.bundle / GTK3_MODULE, self.bundle / GTK4_MODULE, self.bundle / GTK4_LOADER):
                key = theme_cache.source_key(self.bundle, profile)
                path.write_bytes(path.read_bytes() + b"\n")
                self.assertNotEqual(theme_cache.source_key(self.bundle, profile), key, path)
        self.assertTrue(self.app.restore())
        self.assertEqual(self.snapshot(), before)

    def test_damaged_or_linked_cached_resources_are_never_deployed(self):
        style = self.add_personal_theme()
        name = self.app.apply(style=style)
        expected = self.app.state()["files"]
        external = self.bundle / "private"
        self.put(external)
        for fault in ("missing", "edit", "symlink", "hardlink", "fifo"):
            with self.subTest(fault=fault):
                self.app.apply(style="standard")
                cached, = self.cache.iterdir()
                relative = Path(name) / "gtk-4.0/gtk.css"
                sheet = cached / relative
                sheet.unlink()
                if fault == "edit":
                    self.put(sheet, "破损")
                elif fault == "symlink":
                    sheet.symlink_to(external)
                elif fault == "hardlink":
                    sheet.hardlink_to(external)
                elif fault == "fifo":
                    os.mkfifo(sheet)
                with patch.object(self.integration, "prepare_theme", wraps=self.core.prepare_theme) as render:
                    self.app.apply(style=style)
                    self.assertEqual(render.call_count, 18)
                self.assertEqual(self.integration.manifest(self.app.runtime), expected)
                self.assertFalse((self.app.runtime / "themes" / relative).samefile(external))
                self.assertEqual(external.read_text(), "fixture")

    def test_personal_reuse_rolls_back_and_keeps_manual_edits(self):
        style = self.add_personal_theme()
        name = self.app.apply(style=style)
        for current in ("standard", style):
            with self.subTest(current=current):
                self.app.apply(style=current)
                self.desktop.write({"accent-color": "pink", "color-scheme": "prefer-dark"})
                before = self.snapshot()
                with patch.object(self.desktop, "write", side_effect=RuntimeError("设置已锁定")), \
                        patch.object(self.integration, "prepare_theme", side_effect=AssertionError):
                    with self.assertRaisesRegex(RuntimeError, "设置已锁定"):
                        self.app.apply(style=style)
                self.assertEqual(before, self.snapshot())
                self.desktop.write({"accent-color": "blue", "color-scheme": "prefer-light"})
                with patch.object(self.integration, "prepare_theme", side_effect=AssertionError):
                    self.app.apply(style=style)

        sheet = self.app.runtime / "themes" / name / "gtk-3.0/gtk.css"
        self.put(sheet, "我的修改")
        before = self.snapshot()
        for action in (self.app.apply, self.app.restore):
            with self.assertRaisesRegex(RuntimeError, "本地修改"):
                action()
            self.assertEqual(before, self.snapshot())

    def test_personal_cache_eviction_and_unavailable_directory(self):
        style = self.add_personal_theme()
        with patch.object(self.integration.theme_cache, "MAX_VARIANTS", 1):
            self.app.apply(style=style)
            first = self.app.state()["resources"]
            self.app.apply(style="user-harbor-swell")
            second = self.app.state()["resources"]
            self.app.apply(style="standard")
            self.assertFalse((self.cache / first).exists())
            self.assertTrue((self.cache / second).is_dir())
            outside = self.cache.rename(self.bundle / "outside")
            self.cache.symlink_to(outside)
            with patch.object(self.integration, "prepare_theme", wraps=self.core.prepare_theme) as render:
                self.app.apply(style="user-harbor-swell")
                self.assertEqual(render.call_count, 18)
                self.app.apply(style=style)
                self.app.restore()
            self.assertEqual(list(outside.iterdir()), [outside / second])

    def test_invalid_import_rejected_before_preview_or_deployment(self):
        from themebridge import preview
        from themebridge.catalog import load_catalog
        from themebridge.packages import read_theme, register

        catalog = load_catalog(self.core.ROOT)
        style = register(catalog, read_theme(self.core.ROOT / "examples/harbor.tbtheme"))
        catalog.profiles[style]["mix"]["hover"] = 12.0
        self.put(self.bundle / self.core.IMPORT_MARKER, "ThemeBridge\n")
        before = self.snapshot()
        # 模拟导入后内存中的配置受损，两条路径均须在启动或写入前拦截。
        with patch.object(self.core, "CATALOG", catalog), patch.object(self.integration, "CATALOG", catalog), \
                patch.object(self.integration, "theme_name", catalog.theme_name), \
                patch.object(preview, "theme_name", catalog.theme_name):
            with self.assertRaisesRegex(ValueError, r"mix\.hover"):
                preview.launch(self.bundle, "qt6", "blue", False, style)
            with self.assertRaisesRegex(ValueError, r"mix\.hover"):
                self.app.apply(style=style)
        self.assertEqual(self.snapshot(), before)

    def test_concurrent_apply_reads_settings_after_lock_even_after_cache_clear(self):
        # 两个独立进程分别在写入前、取得锁前停下。第二个进程没有运行主循环。
        script = """
import fcntl
from pathlib import Path
import sys
from themebridge import integration
from themebridge.core import Desktop

integration.BUNDLE = integration.ROOT = Path(sys.argv[1])
store = integration.DesktopIntegration(Desktop())
assert store.data == Path.home() / "data" and store.config == Path.home() / "config"
if sys.argv[2] == "first":
    store.desktop.write({"gtk-theme": "Initial"})
    check = store._checked_state
    def pause():
        print("locked", flush=True)
        input()
        store.desktop.write({"accent-color": "teal", "color-scheme": "prefer-dark"})
        return check()
    store._checked_state = pause
    store.apply(style="enhanced")
else:
    assert store.desktop.current()["gtk-theme"] == "Initial"
    lock = fcntl.flock
    def observe(fd, flags):
        try:
            lock(fd, flags | fcntl.LOCK_NB)
        except BlockingIOError:
            print("waiting", flush=True)
            lock(fd, flags)
    fcntl.flock = observe
    store.apply(style="soft")
    assert store.desktop.current()["gtk-theme"] == "ThemeBridge-soft-teal-dark"
    assert store.state()["last"] == {"gtk-theme": "ThemeBridge-soft-teal-dark"}
    assert store.state()["selection"]["style"] == "soft"
    assert store.restore()
    assert store.desktop.explicit() == {"gtk-theme": "Initial", "accent-color": "teal",
                                        "color-scheme": "prefer-dark"}
"""

        def process(role, signal):
            running = self.enterContext(subprocess.Popen(
                [sys.executable, "-c", script, self.bundle, role],
                env=dict(os.environ, GSETTINGS_BACKEND="keyfile", DBUS_SESSION_BUS_ADDRESS="disabled:"),
                cwd=self.core.ROOT, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE))
            self.addCleanup(running.kill)
            self.assertTrue(select.select([running.stdout], [], [], 15)[0])
            self.assertEqual(running.stdout.readline().strip(), signal)
            return running

        first = process("first", "locked")
        shutil.rmtree(Path(os.environ["XDG_CACHE_HOME"]) / "themebridge")
        second = process("second", "waiting")
        first.communicate("\n", timeout=30)
        self.assertEqual(first.returncode, 0)
        self.assertEqual(second.wait(timeout=30), 0)

    def test_shared_xdg_root_keeps_personal_files_out_of_managed_resources(self):
        root = Path.home() / "shared"
        with patch.dict(os.environ, {f"XDG_{key}_HOME": str(root) for key in ("CONFIG", "DATA", "CACHE")}):
            self.app = self.integration.DesktopIntegration(self.desktop)
            style = self.add_personal_theme()
            saved = self.core.theme_folder() / "harbor.tbtheme"
            original = saved.read_bytes()
            self.assertFalse(saved.is_relative_to(self.app.runtime))
            self.app.apply(style=style)
            self.assertEqual(self.app.state()["selection"], self.core.CATALOG.selection(style))
            self.app.apply(style="enhanced")
            self.assertTrue(self.app.restore())
            self.assertFalse(self.app.runtime.exists())
            self.assertEqual(saved.read_bytes(), original)

    def test_publish_only_after_preferences_and_keep_snapshot_after_cache_clear(self):
        personal = self.add_personal_theme()
        original = self.snapshot()
        write = self.desktop.write
        for style in ("soft", personal, "user-harbor-swell", "standard"):
            previous = self.app.state()

            def observe(values):
                def check_entries():
                    self.assertEqual(self.app.state(), previous)
                    self.assert_entry_readable(values["gtk-theme"])
                    if previous:
                        self.assert_entry_readable(previous["last"]["gtk-theme"])

                check_entries()
                write(values)
                check_entries()

            with patch.object(self.desktop, "write", side_effect=observe) as observed:
                self.app.apply(style=style)
                observed.assert_called_once()
            self.assert_single_entry()
            state = self.app.state()
            self.assertEqual(state["selection"], self.core.CATALOG.selection(style))
            self.assertEqual(state["last"]["gtk-theme"], self.desktop.current()["gtk-theme"])
            self.assertEqual(state["before"], original[0])
            shutil.rmtree(self.cache.parent)
            self.assertEqual(self.app.state(), state)
            self.assertEqual(self.integration.manifest(self.app.runtime), state["files"])
        self.assertTrue(self.app.restore())
        self.assertEqual(self.snapshot(), original)

    def test_interrupt_after_each_file_write_rolls_back(self):
        self.put(self.app.css, OLD_IMPORT + "\n/* 保留 */")
        self.app.css.chmod(0o640)
        write = self.integration.write
        for operation in ("apply", "restore"):
            if operation == "restore":
                self.app.apply(style="soft")
            before = self.snapshot()
            files = [self.app.css, self.app.environment, self.app.gtk3_environment, self.app.autostart]
            if operation == "apply":
                files.append(self.app.marker)
            for target in files:
                with self.subTest(operation=operation, path=target):
                    interrupted = False

                    def fault(path, value):
                        nonlocal interrupted
                        write(path, value)
                        if path == target and not interrupted:
                            interrupted = True
                            raise KeyboardInterrupt

                    with patch.object(self.integration, "write", fault), self.assertRaises(KeyboardInterrupt):
                        getattr(self.app, operation)()
                    self.assertTrue(interrupted)
                    self.assertEqual(self.snapshot(), before)
        self.assertTrue(self.app.restore())

    def test_settings_interruption_preserves_external_changes(self):
        self.app.apply(style="standard")
        self.desktop.write({"accent-color": "teal", "color-scheme": "prefer-dark"})
        before, files = self.snapshot()
        write = self.desktop.write
        interrupted = False

        def fault(values):
            nonlocal interrupted
            write(values)
            if not interrupted:
                interrupted = True
                write({"accent-color": "slate"})
                raise OSError("桌面写入中断")

        with patch.object(self.desktop, "write", fault), self.assertRaisesRegex(OSError, "中断"):
            self.app.apply(style="soft")
        self.assertEqual(self.snapshot(), (before | {"accent-color": "slate"}, files))
        self.assertTrue(self.app.restore())
        self.assertEqual(self.desktop.current()["accent-color"], "slate")

    def test_link_and_resource_interruption_preserves_old_deployment(self):
        personal = self.add_personal_theme()
        initial = self.snapshot()
        original = Path.symlink_to

        def failed_link(path, *args, **kwargs):
            original(path, *args, **kwargs)
            raise OSError("新入口中断")

        with patch.object(Path, "symlink_to", failed_link), self.assertRaisesRegex(OSError, "入口中断"):
            self.app.apply()
        self.assertEqual(self.snapshot(), initial)
        self.app.apply(style=personal)
        before = self.snapshot()
        rename = Path.rename

        def failed_move(path, target):
            result = rename(path, target)
            if path in (self.app.runtime, self.app.runtime / "themes"):
                raise OSError("资源移动中断")
            return result

        with patch.object(Path, "rename", failed_move):
            for action in (lambda: self.app.apply(style="standard"), self.app.restore):
                with self.assertRaisesRegex(OSError, "移动中断"):
                    action()
                self.assertEqual(self.snapshot(), before)
        self.assertTrue(self.app.restore())
        self.assertEqual(self.snapshot(), initial)

    def test_interrupted_entry_removal_restores_preferences_and_links(self):
        old = self.public / self.app.apply(style="soft")
        self.desktop.write({"accent-color": "teal"})
        before = self.snapshot()
        unlink = Path.unlink

        def interrupt(path, *args, **kwargs):
            unlink(path, *args, **kwargs)
            if path == old:
                raise KeyboardInterrupt

        for action in (self.app.sync, lambda: self.app.apply(style="enhanced"), self.app.restore):
            with patch.object(Path, "unlink", interrupt), self.assertRaises(KeyboardInterrupt):
                action()
            self.assertEqual(self.snapshot(), before)

    def test_replaced_old_link_is_preserved_during_switch(self):
        old = self.public / self.app.apply(style=self.add_personal_theme())
        self.desktop.write({"accent-color": "teal"})
        source = old.readlink()
        replacement = self.bundle / "personal"
        self.put(replacement / "notes", "保留")
        write = self.desktop.write
        before = self.snapshot()

        def replace(values):
            write(values)
            if values.get("gtk-theme") != old.name:
                old.unlink()
                old.symlink_to(replacement)

        for action in (self.app.sync, lambda: self.app.apply(style="user-harbor-swell")):
            with patch.object(self.desktop, "write", replace), self.assertRaises(RuntimeError):
                action()
            self.assertEqual(old.readlink(), replacement)
            self.assertEqual((old / "notes").read_text(), "保留")
            old.unlink()
            old.symlink_to(source)
            self.assertEqual(self.snapshot(), before)

    def test_marker_failure_after_settings_rolls_back_sync_and_apply(self):
        self.app.apply(style="soft")
        self.desktop.write({"accent-color": "teal"})
        self.check_failed_publish(self.app.sync, lambda: self.app.apply(style="enhanced"))
        self.assertTrue(self.app.sync())
        self.assert_single_entry()
        self.assertTrue(self.app.restore())
        self.assertEqual(self.desktop.current()["accent-color"], "teal")

    def test_marker_failure_restores_personal_resources(self):
        self.app.apply(style=self.add_personal_theme())
        self.desktop.write({"accent-color": "teal"})
        self.check_failed_publish(self.app.sync, lambda: self.app.apply(style="user-harbor-swell"))
        self.app.apply(style="user-harbor-swell")
        self.assert_single_entry()
        self.assertTrue(self.app.restore())

    def test_same_name_personal_update_rolls_back_on_publish_failure(self):
        style = self.add_personal_theme()
        self.desktop.write({"accent-color": "pink", "color-scheme": "prefer-dark"})
        name = self.app.apply(style=style)
        state = self.app.state()
        sheet = self.public / name / "gtk-4.0/gtk.css"
        original = sheet.read_text()
        source = self.core.gtk_template(self.bundle, "pink", True, style)
        self.put(source / "gtk-4.0/gtk.css", "/* 新版本 */")
        self.check_failed_publish(self.app.apply)
        self.assertEqual(sheet.read_text(), original)
        self.assert_single_entry()
        self.assertEqual(self.app.apply(), name)
        self.assert_single_entry()
        self.assertEqual(sheet.read_text(), "/* 新版本 */")
        self.assertNotEqual(self.app.state()["resources"], state["resources"])
        self.assertEqual(self.app.state()["before"], state["before"])
        self.assertTrue(self.app.restore())

    def check_failed_publish(self, *actions):
        before = self.snapshot()
        write = self.integration.write
        for action in actions:
            failed = False

            def fault(path, value):
                nonlocal failed
                write(path, value)
                if path == self.app.marker and not failed:
                    failed = True
                    raise OSError("发布中断")

            with patch.object(self.integration, "write", fault), self.assertRaisesRegex(OSError, "发布中断"):
                action()
            self.assertTrue(failed)
            self.assertEqual(self.snapshot(), before)

    def test_old_resources_modified_after_planning_are_preserved(self):
        style = self.add_personal_theme()
        self.app.apply(style=style)
        plan = self.app.plan
        added = self.app.runtime / "themes/notes"

        def changed(*args):
            result = plan(*args)
            self.put(added, "个人文件")
            return result

        before = self.snapshot()
        for action in (lambda: self.app.apply(style="soft"), self.app.restore):
            with patch.object(self.app, "plan", changed), self.assertRaisesRegex(RuntimeError, "本地修改"):
                action()
            self.assertEqual(added.read_text(), "个人文件")
            added.unlink()
            self.assertEqual(self.snapshot(), before)

    def test_missing_autostart_can_be_repaired_or_restored(self):
        before = self.snapshot()
        self.app.apply(style="soft")
        launcher = self.app.autostart.read_bytes()
        self.app.autostart.unlink()
        applied = self.core.applied_theme(self.app.state(), self.desktop.current())
        self.assertEqual(applied.gtk_status(self.app.autostart.is_file(), False, only_issues=True),
                         "缺少同步启动项，请重新应用主题")
        self.app.apply()
        self.assertEqual(self.app.autostart.read_bytes(), launcher)
        self.assertEqual(applied.gtk_status(self.app.autostart.is_file(), False, only_issues=True), "")
        self.app.autostart.unlink()
        self.assertTrue(self.app.restore())
        self.assertEqual(self.snapshot(), before)

    def test_stale_watcher_does_not_sync_without_autostart_or_after_handoff(self):
        self.app.apply()
        launcher = self.app.autostart.read_bytes()
        self.app.autostart.unlink()
        self.desktop.write({"accent-color": "teal"})
        self.assertFalse(self.app.sync(automatic=True))
        self.assertTrue(self.app.sync())
        self.app.autostart.write_bytes(launcher)
        self.desktop.write({"accent-color": "pink"})
        with patch.object(self.integration, "ROOT", self.bundle / "other"):
            self.assertFalse(self.app.sync(automatic=True))
        self.assertTrue(self.app.sync(automatic=True))

    def test_replaced_public_directory_is_never_used(self):
        external = self.app.data / "other"
        external.mkdir(parents=True)
        (self.app.data / "themes").symlink_to(external)
        with self.assertRaisesRegex(RuntimeError, "符号链接"):
            self.app.apply()
        self.assertFalse(list(external.iterdir()))
        self.assertFalse(self.app.integrated)

    def test_foreign_file_added_while_rolling_back_is_retained(self):
        personal = self.add_personal_theme()
        self.app.apply(style="soft")
        previous = self.app.state()
        settings = self.desktop.explicit()

        def fail(_values):
            self.put(self.app.runtime / "themes/notes", "刚刚添加")
            raise OSError("写入中断")

        with patch.object(self.desktop, "write", fail), self.assertRaisesRegex(RuntimeError, "已保留文件"):
            self.app.apply(style=personal)
        notes, = self.app.data.glob(".themebridge-conflict-*/themes/notes")
        self.assertEqual(notes.read_text(), "刚刚添加")
        self.assertEqual(self.app.state(), previous)
        self.assertEqual(self.desktop.explicit(), settings)
        self.assertTrue(self.app.restore())
        self.assertEqual(notes.read_text(), "刚刚添加")

    def test_apply_reapply_restore(self):
        self.desktop.write({"gtk-theme": "Previous", "accent-color": "pink", "color-scheme": "prefer-dark"})
        before = self.snapshot()
        self.assertEqual(self.app.apply(), "ThemeBridge-standard-pink-dark")
        self.assertNotIn("auto", self.app.state())
        self.assertTrue(self.app.integrated)
        self.assertEqual(self.desktop.current(), {"accent-color": "pink", "color-scheme": "prefer-dark",
                                                 "gtk-theme": "ThemeBridge-standard-pink-dark"})
        self.assertEqual(len(self.core.THEMES), 18 * len(self.core.STYLES))
        for name in self.core.THEMES:
            self.assertTrue((self.bundle / "themes" / name / "gtk-3.0/gtk.css").is_file())
        self.assert_single_entry()
        applied = self.snapshot()
        self.assertEqual(self.app.apply(), "ThemeBridge-standard-pink-dark")
        self.assertEqual(self.snapshot(), applied)
        self.assertIn("QT_STYLE_OVERRIDE=ThemeBridgeQt", self.app.environment.read_text())
        self.assertIn("QT_QUICK_CONTROLS_STYLE=ThemeBridgeQt", self.app.environment.read_text())
        self.assertFalse(self.launcher.parent.exists())
        self.assertEqual(list(self.app.runtime.iterdir()), [self.app.marker])
        self.assertIn(str(self.app.executable), self.app.autostart.read_text())
        self.assertIn(str(self.bundle / "qt/qt6"), self.app.environment.read_text())
        self.assertIn("watch", self.app.autostart.read_text())
        colors = {"accent-color": "teal", "color-scheme": "prefer-light"}
        self.desktop.write(colors)
        self.assertEqual(self.app.apply(), "ThemeBridge-standard-teal")
        self.assert_single_entry()
        self.assertTrue(self.app.autostart.is_file())
        self.assertEqual(self.app.css.read_text().count(self.app.css_block()), 1)
        self.assertTrue(self.app.restore())
        self.assertFalse(self.app.integrated)
        self.assertFalse(list(self.public.glob("*")))
        self.assertFalse(self.app.restore())
        self.assertEqual(self.snapshot(), (before[0] | colors, before[1]))

    def test_system_colors_never_written_during_deployment(self):
        set_system = self.desktop.write
        set_system({"gtk-theme": "Original", "accent-color": None, "color-scheme": None})
        with patch.object(self.desktop, "write", wraps=set_system) as write:
            first = self.app.apply(style="soft")
            set_system({"accent-color": "pink", "color-scheme": "prefer-dark"})
            self.assertTrue(self.app.sync(automatic=True))
            self.app.apply(style="enhanced")
            self.assertTrue(self.app.restore())
        self.assertEqual([item.args[0] for item in write.call_args_list], [
            {"gtk-theme": first},
            {"gtk-theme": "ThemeBridge-soft-pink-dark"},
            {"gtk-theme": "ThemeBridge-pink-dark"},
            {"gtk-theme": "Original"},
        ])

    def test_qt_scaling_upgrade_and_restore_preserve_old_login_file(self):
        path = self.app.environment
        before = self.snapshot()
        for upgrade in (False, True):
            self.app.apply()
            managed = path.read_text()
            self.assertIn("QT_ENABLE_HIGHDPI_SCALING", managed)
            old = self.app.state()
            del old["qt_hidpi"]
            del old["qt_login"]
            original = self.app.files(old)[path]
            self.assertNotIn("HIGHDPI", original)
            self.assertEqual(original, self.integration.qt_login.login_environment(self.bundle, hidpi=False))
            self.assertIn("QML2_IMPORT_PATH", managed)
            self.assertNotIn("QML2_IMPORT_PATH", original)
            self.put(self.app.marker, json.dumps(old))
            self.put(path, original)
            self.assertTrue(self.app.login_changed)
            self.assertFalse(self.app.paths_changed)
            if upgrade:
                with patch.object(self.app, "_publish", side_effect=RuntimeError("模拟失败")):
                    with self.assertRaisesRegex(RuntimeError, "模拟失败"):
                        self.app.apply()
                self.assertEqual(path.read_text(), original)
                self.assertEqual(self.app.state(), old)
                self.app.apply()
                self.assertFalse(self.app.login_changed)
                self.app.apply()
                self.assertEqual(path.read_text(), managed)
                self.put(path, managed + "QT_SCALE_FACTOR=2\n")
                for action in (self.app.apply, self.app.restore):
                    with self.assertRaisesRegex(RuntimeError, "本地改动"):
                        action()
                self.put(path, managed)
            self.assertTrue(self.app.restore())
            self.assertEqual(self.snapshot(), before)

    def test_gtk3_module_upgrade_preserves_unowned_and_changed_files(self):
        from themebridge.engines import GTK3_MODULE

        path = self.app.gtk3_environment
        existing = path.with_name("80-existing.conf")
        self.put(existing, 'GTK3_MODULES="/my module.so:other"\n')
        before = self.snapshot()
        self.app.apply()
        self.assertFalse(self.app.login_changed)
        self.assertIn(str(self.bundle / GTK3_MODULE), path.read_text())

        # 旧版恢复记录不含模块信息，不能接管同名文件。
        old = self.app.state()
        del old["gtk3_module"]
        del old["gtk4_module"]
        del old["gtk_login"]
        self.put(self.app.marker, json.dumps(old))
        self.assertTrue(self.app.login_changed)
        self.assertFalse(self.app.paths_changed)
        self.put(path, "personal")
        with self.assertRaisesRegex(RuntimeError, "GTK 登录文件.*已被占用"):
            self.app.apply(style="soft")
        self.assertTrue(self.app.restore())
        self.assertEqual(path.read_text(), "personal")
        path.unlink()
        self.assertEqual(self.snapshot(), before)

        self.app.apply()
        self.put(self.app.marker, json.dumps(old))
        path.unlink()
        self.app.apply(style="soft")
        self.assertFalse(self.app.login_changed)
        managed = path.read_text()
        self.put(path, "modified")
        for action in (self.app.apply, self.app.restore):
            with self.assertRaisesRegex(RuntimeError, "本地改动"):
                action()
            self.assertEqual(path.read_text(), "modified")
        self.put(path, managed)
        self.assertTrue(self.app.restore())
        self.assertEqual(self.snapshot(), before)

    def test_program_menu_and_unrelated_launchers_are_never_managed(self):
        self.put(self.launcher, "个人启动项")
        other = self.launcher.with_suffix(".Devel.desktop")
        other.symlink_to(self.launcher)
        before = self.snapshot()
        self.app.apply()
        self.assertEqual(self.launcher.read_text(), "个人启动项")
        self.assertTrue(other.is_symlink())
        self.put(self.launcher, "用户修改")
        self.put(self.app.executable, "由软件包更新")
        self.app.apply(style="enhanced")
        self.app.restore()
        self.assertEqual(self.app.executable.read_text(), "由软件包更新")
        self.assertEqual(self.launcher.read_text(), "用户修改")
        self.put(self.launcher, "个人启动项")
        self.assertEqual(self.snapshot(), before)

    def test_path_change_and_restore_without_original_program(self):
        existing = self.app.environment.with_name("80-user.conf")
        self.put(existing, 'QT_PLUGIN_PATH="/custom/qt"\nQML_IMPORT_PATH="/custom/qml"\n')
        before = self.snapshot()
        self.assertTrue(self.app.paths_changed)
        self.app.apply()
        self.assertFalse(self.app.paths_changed)
        other = self.bundle.rename(self.bundle.with_name("新的安装目录"))
        with patch.object(self.integration, "BUNDLE", other), patch.object(self.integration, "ROOT", other):
            self.assertTrue(self.app.paths_changed)
            self.app.apply()
            self.assert_single_entry()
            self.app.apply(style="soft")
            self.assert_single_entry()
            self.assertIn(other.as_uri(), self.app.css.read_text())
            self.assertIn(str(other), self.app.autostart.read_text())
            self.assertIn(str(other), self.app.gtk3_environment.read_text())
            environment = self.app.environment.read_text()
            self.assertNotIn(str(self.bundle), environment)
            for folder in ("qt/qt6", "qt/qt5", "qt/qml"):
                self.assertIn(str(other / folder), environment)
            self.assertIn("/custom/qml", existing.read_text())
            self.assertFalse(self.app.paths_changed)
        # 原路径已消失，仍能从其他来源恢复设置。
        self.assertTrue(self.app.restore())
        self.assertEqual(self.snapshot(), before)

    def test_unsafe_program_path_and_missing_sync_executable(self):
        before = self.snapshot()
        with patch.object(self.integration, "BUNDLE", self.bundle.with_name('bad$path')):
            with self.assertRaisesRegex(RuntimeError, "程序路径"):
                self.app.files()
        self.app.executable.unlink()
        with self.assertRaisesRegex(RuntimeError, "同步程序"):
            self.app.apply()
        self.assertEqual(before, self.snapshot())

    def test_incompatible_integration_is_left_untouched(self):
        self.app.apply()
        state = self.app.state()
        state["version"] = 999
        self.put(self.app.marker, json.dumps(state))
        before = self.snapshot()
        for action in (self.app.apply, self.app.sync, self.app.restore):
            with self.subTest(action=action.__name__):
                with self.assertRaisesRegex(RuntimeError, "集成记录版本"):
                    action()
                self.assertEqual(self.snapshot(), before)

    def test_css_preserves_user_imports_rules_and_later_edits(self):
        original = '@import url("personal.css");' + "\n/* 用户样式 */\r\nbutton { color: blue; }\r\n"
        self.put(self.app.css, original)
        self.app.css.chmod(0o640)
        self.app.apply()
        self.assertTrue(self.app.css.read_bytes().endswith(original.encode()))
        self.assertIn("用户样式", self.app.css.read_text())
        more = "label { color: red; }\n"
        with self.app.css.open("ab") as f:
            f.write(more.encode())
        self.app.apply()
        self.app.restore()
        self.assertEqual(self.app.css.read_bytes(), (original + more).encode())
        self.assertEqual(self.app.css.stat().st_mode & 0o777, 0o640)

    def test_pause_standalone_imports_in_place_and_restore(self):
        dark = self.app.data / "themes/adw-gtk3-dark/gtk-4.0/accent-widgets.css"
        self.put(dark, "/* 单独安装的样式 */")
        imports = [OLD_IMPORT, f"@import '{dark.as_uri()}';", f"@import url( {dark} );",
                   "@import\nurl('../../.local/share/themes/themebridge-gtk/gtk-4.0/accent-widgets.css');",
                   OLD_IMPORT.replace("../../", "./../../"), OLD_IMPORT]
        original = '@import "personal.css";\r\n  ' + "\r\n\t".join(imports)
        self.put(self.app.css, original)
        self.app.css.chmod(0o640)
        before = self.snapshot()
        for style in (self.core.CATALOG.default, *self.core.STYLES):
            self.app.apply(style=style)
            css = self.integration.read(self.app.css)
            self.assertTrue(css.startswith(self.app.css_block(style)))
            remaining = css.removeprefix(self.app.css_block(style))
            self.assertEqual(re.sub(r"/\*.*?\*/", "", remaining, flags=re.S),
                             '@import "personal.css";\r\n  ' + "\r\n\t" * (len(imports) - 1))
            self.assertFalse(self.app.sync())
        self.app.restore()
        self.assertEqual(self.snapshot(), before)

    def test_ignore_unrelated_paths_comments_and_strings(self):
        original = "\n".join((
            "/* 示例\n" + OLD_IMPORT + "\n*/",
            "label { font-family: '" + OLD_IMPORT + "'; }",
            "@media (prefers-contrast: more) { " + OLD_IMPORT + " }",
            '@import "accent-widgets.css";',
            OLD_IMPORT.replace("adw-gtk3", "private"),
            OLD_IMPORT.replace("accent-widgets.css", "gtk.css"),
            OLD_IMPORT.replace("../../.local/share", "https://example.org"),
            OLD_IMPORT.replace("../../.local/share", "/tmp/custom"),
            OLD_IMPORT.replace("../../.local/share", "file://other/home"),
        ))
        self.put(self.app.css, original)
        self.app.apply()
        self.assertEqual(self.integration.read(self.app.css), self.app.css_block() + original)
        self.app.restore()
        self.assertEqual(self.integration.read(self.app.css), original)

    def test_old_deployment_sync_without_theme_change_and_later_edits(self):
        self.app.apply()
        block = self.app.state()["block"]
        more = "\r\nbutton { color: red; }"
        self.put(self.app.css, OLD_IMPORT + "\r\n" + block + OLD_IMPORT + more)
        before = self.snapshot()
        with patch.object(self.desktop, "write", side_effect=AssertionError):
            self.assertTrue(self.app.sync())
            self.assertFalse(self.app.sync())
        css = self.integration.read(self.app.css)
        self.assertEqual(re.sub(r"/\*.*?\*/", "", css, flags=re.S).count("@import"), 1)
        self.assertEqual(self.snapshot()[0], before[0])
        self.app.apply(style="soft")
        self.app.restore()
        self.assertEqual(self.integration.read(self.app.css), OLD_IMPORT + "\r\n" + OLD_IMPORT + more)

    def test_restore_does_not_revive_removed_or_edited_comments(self):
        self.put(self.app.css, OLD_IMPORT + "\n" + OLD_IMPORT)
        self.app.apply()
        paused = self.app.css.read_text().removeprefix(self.app.css_block()).splitlines()[0]
        edited = paused.replace("adw-gtk3", "adw-gtk3-dark") + "\n/* 个人改动 */"
        self.put(self.app.css, self.app.css_block() + edited)
        self.app.apply()
        self.app.restore()
        self.assertEqual(self.app.css.read_text(), edited)

    def test_sync_preserves_manual_choices_and_rolls_back_legacy_import(self):
        target = self.app.apply()
        self.put(self.app.css, self.app.css_block() + OLD_IMPORT)
        self.desktop.write({"gtk-theme": "other", "accent-color": "green"})
        before = self.snapshot()
        self.assertFalse(self.app.sync())
        self.assertEqual(before, self.snapshot())
        self.desktop.write({"gtk-theme": target})
        self.desktop.a11y.set_boolean("high-contrast", True)
        self.assertFalse(self.app.sync())
        self.assertEqual(self.app.css.read_text(), self.app.css_block() + OLD_IMPORT)
        self.desktop.a11y.set_boolean("high-contrast", False)
        before = self.snapshot()
        with patch.object(self.desktop, "write", side_effect=RuntimeError("locked")):
            with self.assertRaisesRegex(RuntimeError, "locked"):
                self.app.sync()
        self.assertEqual(self.snapshot(), before)
        self.put(self.app.css, OLD_IMPORT)
        with self.assertRaisesRegex(RuntimeError, "导入规则"):
            self.app.sync()
        self.assertEqual(self.app.css.read_text(), OLD_IMPORT)
        self.assertEqual(self.desktop.current()["gtk-theme"], target)

    def test_switch_style_sync_and_restore(self):
        self.put(self.app.css, "/* existing */")
        self.desktop.write({"accent-color": "pink", "color-scheme": "prefer-dark"})
        original = self.snapshot()
        self.app.apply()
        with patch("shutil.copytree", side_effect=AssertionError("unnecessary copy")):
            for style in self.core.STYLES:
                self.app.apply(style=style)
                self.assertIn(self.app.css_block(style), self.app.css.read_text())
                self.assertEqual(self.app.css.read_text().count("/* ThemeBridge begin */"), 1)
                self.desktop.write({"accent-color": "green", "color-scheme": "default"})
                self.assertTrue(self.app.sync())
                self.assertEqual(self.desktop.current()["gtk-theme"],
                                 self.core.theme_name("green", False, style))
                self.desktop.write({"accent-color": "pink", "color-scheme": "prefer-dark"})
                self.app.apply()
                self.assertEqual(self.desktop.current()["gtk-theme"],
                                 self.core.theme_name("pink", True, style))
        self.app.restore()
        self.assertEqual(original, self.snapshot())

    def test_user_import_line_endings(self):
        for ending in ("", "\n", "\r\n"):
            with self.subTest(ending=ending):
                original = '@import url("personal.css");' + ending
                self.put(self.app.css, original)
                self.app.apply()
                self.assertTrue(self.app.css.read_bytes().endswith(original.encode()))
                self.app.restore()
                self.assertEqual(self.app.css.read_bytes(), original.encode())

    def test_empty_css_remains_present(self):
        self.put(self.app.css, "")
        self.app.apply()
        self.app.restore()
        self.assertEqual(self.app.css.read_bytes(), b"")

    def test_watch_syncs_latest_settings_once_at_idle(self):
        from themebridge import sync

        self.desktop.write({"accent-color": "blue", "color-scheme": "prefer-light"})
        self.app.apply(style="soft")
        glib = self.enterContext(patch.object(sync, "GLib"))
        gio = self.enterContext(patch.object(sync, "Gio"))
        monitor = gio.File.new_for_path.return_value.monitor_file.return_value
        sync_now = self.enterContext(patch.object(self.app, "sync", wraps=self.app.sync))

        def dispatch():
            # 直接驱动空闲回调，避免用耗时阈值判断延迟。
            glib.timeout_add.assert_not_called()
            glib.idle_add.assert_called_once()
            callback, = glib.idle_add.call_args.args
            glib.idle_add.reset_mock()
            sync_now.assert_not_called()
            self.assertEqual(callback(), glib.SOURCE_REMOVE)
            sync_now.assert_called_once()
            sync_now.reset_mock()

        def run():
            dispatch()
            self.desktop.write({"accent-color": "green"})
            glib.idle_add.assert_called_once()
            file_changed = monitor.connect.call_args.args[1]
            file_changed(monitor, self.app.autostart, None, gio.FileMonitorEvent.CHANGED)
            self.desktop.write({"accent-color": "pink", "color-scheme": "prefer-dark"})
            dispatch()
            self.assertEqual(self.desktop.current()["gtk-theme"], "ThemeBridge-soft-pink-dark")

            # 写回 gtk-theme 时产生的新通知排到下一轮，退出时应取消。
            glib.idle_add.assert_called_once()
            glib.unix_signal_add.call_args.args[2]()

        glib.MainLoop.return_value.run.side_effect = run
        sync.run_loop(self.app)
        glib.MainLoop.return_value.quit.assert_called_once()
        glib.source_remove.assert_any_call(glib.idle_add.return_value)
        glib.source_remove.assert_any_call(glib.unix_signal_add.return_value)
        monitor.cancel.assert_called_once()
        self.desktop.write({"accent-color": "teal"})
        glib.idle_add.assert_called_once()

    def test_sync_uses_latest_preferences_when_link_creation_races(self):
        self.desktop.write({"accent-color": "blue", "color-scheme": "prefer-light"})
        self.app.apply(style="soft")
        self.desktop.write({"accent-color": "red"})
        change_link = self.integration.change_link

        def change(path, source, target, rollback):
            change_link(path, source, target, rollback)
            if target and path.name == "ThemeBridge-soft-red":
                self.desktop.write({"accent-color": "teal", "color-scheme": "prefer-dark"})

        with patch.object(self.integration, "change_link", change):
            self.assertTrue(self.app.sync(automatic=True))
        self.assert_single_entry()
        self.assertEqual(self.desktop.current()["gtk-theme"], "ThemeBridge-soft-teal-dark")
        self.assertFalse(self.app.sync())
        self.assertTrue(self.app.restore())

    def test_sync_preserves_external_choice_during_switch(self):
        self.app.apply(style="enhanced")
        self.desktop.write({"accent-color": "red"})
        state = self.app.state()
        name, = state["themes"]
        write = self.desktop.write

        def external(values):
            write(values)
            write({"gtk-theme": "Other"})

        with patch.object(self.desktop, "write", external):
            self.assertFalse(self.app.sync())
        self.assertEqual(self.app.state(), state)
        self.assertEqual(self.desktop.current()["gtk-theme"], "Other")
        self.assertEqual(list(self.public.iterdir()), [self.public / name])
        self.assertTrue(self.app.restore())
        self.assertEqual(self.desktop.current()["gtk-theme"], "Other")

    def test_sync_stops_when_high_contrast_or_autostart_changes_during_preparation(self):
        self.app.apply(style="standard")
        self.desktop.write({"accent-color": "pink"})
        expected = self.app.state()
        check = self.integration.gtk_adapter.check_entry
        for preference in ("contrast", "autostart"):
            def interrupt(data, name, state):
                check(data, name, state)
                if preference == "contrast":
                    self.desktop.a11y.set_boolean("high-contrast", True)
                else:
                    self.app.autostart.unlink()

            original = self.app.autostart.read_bytes()
            with patch.object(self.integration.gtk_adapter, "check_entry", interrupt):
                self.assertFalse(self.app.sync(automatic=True))
            self.assert_single_entry()
            self.assertEqual(self.app.state(), expected)
            self.desktop.a11y.set_boolean("high-contrast", False)
            if not self.app.autostart.exists():
                self.app.autostart.write_bytes(original)
        self.assertTrue(self.app.sync())
        self.assertTrue(self.app.restore())

    def test_sync_does_not_publish_modified_private_color(self):
        style = self.add_personal_theme()
        self.desktop.write({"accent-color": "pink", "color-scheme": "prefer-light"})
        self.app.apply(style=style)
        self.desktop.write({"accent-color": "red"})
        name = self.core.theme_name("red", False, style)
        sheet = self.app.runtime / "themes" / name / "gtk-4.0/tokens.css"
        original = sheet.read_bytes()
        sheet.write_text("/* 手动修改 */")
        before = self.snapshot()
        with self.assertRaisesRegex(RuntimeError, "本地修改"):
            self.app.sync()
        self.assertEqual(self.snapshot(), before)
        sheet.write_bytes(original)
        self.assertTrue(self.app.sync(automatic=True))
        self.assertFalse(self.app.sync())
        self.assert_single_entry()
        self.assertTrue(self.app.restore())

    def test_sync_requires_recorded_gtk4_module_and_loader_before_publishing(self):
        from themebridge.engines import GTK4_LOADER, GTK4_MODULE

        self.app.apply(style="soft")
        self.assertTrue(self.app.state()["gtk4_module"])
        self.desktop.write({"accent-color": "green", "color-scheme": "prefer-dark"})
        expected = self.snapshot()
        for name in (GTK4_MODULE, GTK4_LOADER):
            binary = self.bundle / name
            backup = binary.with_suffix(".old")
            binary.rename(backup)
            try:
                with self.assertRaisesRegex(RuntimeError, "GTK 4 设置模块不可用"):
                    self.app.sync(automatic=True)
                self.assertEqual(self.snapshot(), expected)
                binary.symlink_to(backup)
                with self.assertRaisesRegex(RuntimeError, "GTK 4 设置模块不可用"):
                    self.app.sync()
                self.assertEqual(self.snapshot(), expected)
            finally:
                backup.replace(binary)
        alien = (self.bundle / GTK4_LOADER).with_name("other.so")
        self.put(alien)
        with self.assertRaisesRegex(RuntimeError, "GTK 4 模块目录"):
            self.app.sync()
        self.assertEqual(self.snapshot(), expected)
        alien.unlink()
        self.assertTrue(self.app.sync(automatic=True))
        self.assert_single_entry()
        self.assertEqual(self.desktop.current()["gtk-theme"], self.core.theme_name("green", True, "soft"))
        self.assertFalse(self.app.sync())
        self.assertTrue(self.app.restore())

    def test_sync_and_manual_user_choices(self):
        self.assertFalse(self.app.sync())
        self.desktop.write({"accent-color": "pink", "color-scheme": "prefer-dark"})
        self.app.apply()
        self.assertFalse(self.app.sync())
        self.desktop.write({"accent-color": "purple", "color-scheme": "default"})
        self.assertTrue(self.app.sync())
        self.assertEqual(self.desktop.current()["gtk-theme"], "ThemeBridge-standard-purple")
        self.assert_single_entry()
        self.assertFalse(self.app.sync())
        self.desktop.write({"gtk-theme": "Manual", "accent-color": "red"})
        self.assertFalse(self.app.sync())
        chosen = self.desktop.explicit()
        self.app.restore()
        self.assertEqual(self.desktop.explicit(), chosen)

    def test_undeployed_catalog_name_is_an_external_choice(self):
        self.desktop.write({"accent-color": "pink", "color-scheme": "prefer-dark"})
        self.app.apply(style="soft")
        name = self.core.theme_name("pink", True, "enhanced")
        external = self.public / name
        external.symlink_to(self.bundle / "themes" / name)
        self.desktop.write({"gtk-theme": name, "accent-color": "green"})
        before = self.snapshot()
        self.assertFalse(self.app.sync())
        self.assertFalse(self.app.sync(automatic=True))
        self.assertEqual(self.snapshot(), before)
        self.desktop.write({"accent-color": "pink"})
        before = self.snapshot()
        with self.assertRaises(RuntimeError):
            self.app.apply(style="enhanced")
        self.assertEqual(self.snapshot(), before)
        self.assertTrue(self.app.restore())
        self.assertEqual(self.desktop.current()["gtk-theme"], name)
        self.assertEqual(list(self.public.iterdir()), [external])
        self.assertEqual(external.readlink(), self.bundle / "themes" / name)

    def test_sync_switches_managed_variant_without_color_change(self):
        from themebridge import diagnostics

        self.enterContext(patch.object(diagnostics, "BUNDLE", self.bundle))
        self.put(self.app.css, "/* personal */\r\n")
        self.desktop.write({"accent-color": "pink", "color-scheme": "prefer-dark"})
        original = self.snapshot()
        self.app.apply(style="soft")
        before = self.app.state()["before"]
        for style in ("enhanced", "standard", "soft"):
            self.create_multi_entry()
            target = self.core.theme_name("pink", True, style)
            self.desktop.write({"gtk-theme": target})
            with patch.object(diagnostics, "_probe", return_value="ok"):
                report = diagnostics.check_theme(self.desktop.current(), False)
            self.assertIn("用户样式与当前变体不匹配", report.problems)
            # 即使换了运行来源，也要继续使用上次应用的资源。
            with patch.object(self.integration, "BUNDLE", self.bundle / "new"):
                self.assertTrue(self.app.sync())
                self.assertFalse(self.app.sync())
            self.assert_single_entry()
            state = self.app.state()
            self.assertEqual(state["style"], style)
            self.assertEqual(state["block"], self.app.css_block(style))
            self.assertEqual(state["before"], before)
            self.assertEqual(self.integration.read(self.app.css), state["block"] + "/* personal */\r\n")
            with patch.object(diagnostics, "_probe", return_value="ok"):
                self.assertFalse(diagnostics.check_theme(self.desktop.current(), False).problems)
        self.app.restore()
        self.assertEqual(self.snapshot(), original)

    def test_sync_variant_failure_preserves_import_settings_and_marker(self):
        self.desktop.write({"accent-color": "pink"})
        self.app.apply(style="standard")
        self.create_multi_entry()
        self.desktop.write({"gtk-theme": "ThemeBridge-soft-purple"})
        before = self.snapshot()
        with patch.object(self.desktop, "write", side_effect=RuntimeError("设置已锁定")):
            with self.assertRaisesRegex(RuntimeError, "设置已锁定"):
                self.app.sync()
        self.assertEqual(self.snapshot(), before)
        sheet = self.bundle / "themes/ThemeBridge-soft-blue/gtk-4.0/accent-widgets.css"
        sheet.unlink()
        with self.assertRaisesRegex(RuntimeError, "主题文件不完整"):
            self.app.sync()
        self.assertEqual(self.snapshot(), before)

    def test_sync_rejects_foreign_theme_and_invalid_installation(self):
        self.app.apply()
        self.desktop.write({"accent-color": "purple"})
        other = self.bundle / "foreign-theme"
        self.put(other / "gtk-3.0/gtk.css")
        self.put(other / "gtk-4.0/gtk.css")
        link = self.public / "ThemeBridge-standard-purple"
        for multi in (False, True):
            if multi:
                self.create_multi_entry()
                link.unlink()
            link.symlink_to(other)
            before = self.snapshot()
            with self.assertRaises(RuntimeError):
                self.app.sync()
            self.assertEqual(self.snapshot(), before)
            link.unlink()
        link.symlink_to(self.bundle / "themes" / link.name)
        state = self.app.state()
        state["config"] = str(self.bundle / "other-config")
        self.put(self.app.marker, json.dumps(state))
        before = self.snapshot()
        with self.assertRaises(RuntimeError):
            self.app.sync()
        self.assertEqual(self.snapshot(), before)

    def test_high_contrast_suspends_changes(self):
        self.desktop.a11y.set_boolean("high-contrast", True)
        before = self.snapshot()
        with self.assertRaises(RuntimeError):
            self.app.apply()
        self.assertEqual(before, self.snapshot())
        self.desktop.a11y.set_boolean("high-contrast", False)
        self.desktop.write({"accent-color": "red"})
        self.app.apply()
        self.desktop.a11y.set_boolean("high-contrast", True)
        self.desktop.write({"accent-color": "teal"})
        self.assertFalse(self.app.sync())
        self.assertEqual(self.desktop.current()["gtk-theme"], "ThemeBridge-standard-red")
        self.desktop.a11y.set_boolean("high-contrast", False)
        self.assertTrue(self.app.sync())
        self.assertEqual(self.desktop.current()["gtk-theme"], "ThemeBridge-standard-teal")

    def test_external_files_and_symlinks_block_first_apply(self):
        self.desktop.write({"accent-color": "teal"})
        target = self.bundle / "private"
        self.put(target, "private")
        for path in (self.app.environment, self.app.autostart,
                     self.public / "ThemeBridge-standard-teal", self.app.css, self.app.runtime):
            with self.subTest(path=path):
                path.parent.mkdir(parents=True, exist_ok=True)
                if path in (self.app.css, self.app.runtime):
                    path.symlink_to(target)
                else:
                    self.put(path, "external")
                before = self.snapshot()
                with self.assertRaises(RuntimeError):
                    self.app.apply()
                self.assertEqual(self.snapshot(), before)
                self.assertEqual(target.read_text(), "private")
                path.unlink()

    def test_local_changes_prevent_overwrite_and_restore(self):
        name = self.app.apply()
        for path in (self.app.css, self.app.environment, self.app.autostart,
                     self.public / name):
            with self.subTest(path=path):
                link = path.readlink() if path.is_symlink() else None
                if link:
                    path.unlink()
                else:
                    previous = path.read_bytes()
                self.put(path, "edited")
                before = self.snapshot()
                for action in (self.app.apply, self.app.restore):
                    with self.assertRaises(RuntimeError):
                        action()
                    self.assertEqual(self.snapshot(), before)
                if link:
                    path.unlink()
                    path.symlink_to(link)
                else:
                    path.write_bytes(previous)
        self.assertTrue(self.app.restore())

    def test_invalid_inputs_and_incomplete_bundle(self):
        before = self.snapshot()
        for removed in ({"accent": "pink"}, {"scheme": "prefer-dark"}, {"auto": False}):
            with self.subTest(removed=removed), self.assertRaises(TypeError):
                self.app.apply(**removed)
            self.assertEqual(self.snapshot(), before)
        last = self.core.components(self.bundle, "slate", True)
        quick = self.bundle / "qt/qml/ThemeBridgeQt"
        for path in (last["gtk3"], last["gtk3"].parent / "gtk-dark.css",
                     last["qt5"], last["qt6"], last["quick"],
                     last["gtk4"].parent / "gtk-dark.css", quick / "Button.qml", quick / "Theme/qmldir"):
            with self.subTest(path=path):
                path.unlink()
                with self.assertRaises(RuntimeError):
                    self.app.apply()
                self.assertEqual(self.snapshot(), before)
                self.put(path)

    def test_settings_failure_rolls_back_apply_update_and_restore(self):
        self.put(self.app.css, "/* user */")
        for stage in ("install", "update", "remove"):
            with self.subTest(stage=stage):
                if stage == "update":
                    self.app.apply(style="soft")
                    self.put(self.bundle / "bin/themebridge", "new executable")
                before = self.snapshot()
                with patch.object(self.desktop, "write", side_effect=RuntimeError("locked")):
                    with self.assertRaisesRegex(RuntimeError, "locked"):
                        if stage == "remove":
                            self.app.restore()
                        else:
                            self.app.apply(style="enhanced")
                self.assertEqual(self.snapshot(), before)

    def test_partial_file_failure_restores_earlier_writes(self):
        self.put(self.app.css, OLD_IMPORT + "\r\n/* original */\n")
        before = self.snapshot()
        write = self.integration.write

        def fail_autostart(path, text):
            if path == self.app.autostart:
                raise OSError("no space")
            write(path, text)

        with patch.object(self.integration, "write", fail_autostart):
            with self.assertRaisesRegex(OSError, "no space"):
                self.app.apply()
        self.assertEqual(self.snapshot(), before)

    def test_removing_gtk_respects_external_choice_made_during_deployment(self):
        self.desktop.write({"gtk-theme": "Original"})
        self.app.apply(style="soft")
        plan = self.app.plan

        def change_theme(old, new):
            result = plan(old, new)
            self.desktop.write({"gtk-theme": "External"})
            return result

        with patch.object(self.integration, "INSTALLED", ("qt",)), patch.object(self.app, "plan", change_theme):
            self.app.apply()
        self.assertEqual(self.app.state()["last"], {})
        self.assertFalse(self.app.autostart.exists())
        self.assertEqual(self.desktop.current()["gtk-theme"], "External")
        self.assertFalse(list(self.public.iterdir()))
        self.assertTrue(self.app.restore())
        self.assertEqual(self.desktop.current()["gtk-theme"], "External")

    def test_removing_gtk_rolls_back_if_retired_entry_is_reselected(self):
        self.app.apply(style="soft")
        self.create_multi_entry()
        settings, files = self.snapshot()
        choice = self.core.theme_name("blue", False, "standard")
        with patch.object(self.integration, "INSTALLED", ("qt",)), self.select_during_removal(choice):
            with self.assertRaisesRegex(RuntimeError, "GTK 主题已改变"):
                self.app.apply()
        self.assertEqual(self.snapshot(), (settings | {"gtk-theme": choice}, files))
        self.assertTrue(self.app.restore())

    def test_legacy_install_without_gtk_requires_original_manager_or_adapter(self):
        self.create_legacy()
        before = self.snapshot()
        with patch.object(self.integration, "INSTALLED", ("qt",)):
            with self.assertRaisesRegex(RuntimeError, "原管理器"):
                self.app.migrate()
        self.assertEqual(self.snapshot(), before)

    def test_migrate_v1_keeps_actual_variant_across_program_handoff(self):
        self.desktop.write({"gtk-theme": "Original", "accent-color": "pink", "color-scheme": "prefer-dark"})
        self.put(self.app.css, "/* 保留原来的用户样式 */\n")
        initial, files = self.snapshot()
        self.app.apply(style="soft")
        self.create_multi_entry()
        old = self.app.state()
        # 旧版同步可能只改过系统主题名。随后用户又改了强调色。
        name = self.core.theme_name("green", True, "enhanced")
        self.desktop.write({"gtk-theme": name, "accent-color": "teal"})
        settings = self.desktop.explicit()
        package = self.bundle.rename(self.bundle.with_name("发行包"))
        with patch.object(self.integration, "BUNDLE", package), patch.object(self.integration, "ROOT", package):
            with patch.object(self.desktop, "write", side_effect=AssertionError):
                self.assertTrue(self.app.migrate())
                migrated = self.snapshot()
                self.assertFalse(self.app.migrate())
                self.assertEqual(self.snapshot(), migrated)
            self.assertEqual(self.desktop.explicit(), settings)
            self.assert_single_entry()
            new = self.app.state()
            self.assertEqual(new["last"], old["last"] | {"gtk-theme": name})
            self.assertEqual(new["before"], initial)
            self.assertEqual(new["selection"], self.core.CATALOG.selection("enhanced"))
            self.assertEqual(new["block"], self.app.css_block("enhanced"))
            self.assertIn(new["block"], self.app.css.read_text())
            self.assertNotIn("auto", new)
            self.assertIn(str(package / "bin/themebridge"), self.app.autostart.read_text())
            self.assertIn(str(package / "qt"), self.app.environment.read_text())
            self.assertFalse(self.app.paths_changed)
        self.assertTrue(self.app.restore())
        self.assertEqual(self.snapshot(), (initial | {"accent-color": "teal"}, files))

    def test_migrate_v1_personal_without_selection_or_cache_stamp(self):
        personal = self.add_personal_theme()
        self.desktop.write({"gtk-theme": "Original", "accent-color": "red", "color-scheme": "prefer-dark"})
        before = self.snapshot()
        self.app.apply(style=personal)
        self.create_multi_entry(personal)
        old = self.app.state()
        del old["selection"], old["resources"]
        self.put(self.app.marker, json.dumps(old))
        settings = self.desktop.explicit()
        self.assertTrue(self.app.migrate())
        self.assertFalse(self.app.migrate())
        self.assertEqual(self.desktop.explicit(), settings)
        self.assert_single_entry()
        new = self.app.state()
        self.assertEqual(new["selection"], self.core.CATALOG.selection(personal))
        self.assertEqual(new["before"], before[0])
        self.assertEqual(new["last"], old["last"])
        self.assertNotIn("auto", new)
        self.assertTrue(self.app.autostart.is_file())
        self.assertEqual(len(list((self.app.runtime / "themes").iterdir())), 18)
        self.assertEqual(self.integration.manifest(self.app.runtime), new["files"])
        self.assertTrue(self.app.restore())
        self.assertEqual(self.snapshot(), before)

    def test_migrate_v1_apply_without_style_follows_active_builtin_of_72_entries(self):
        personal = self.add_personal_theme()
        self.desktop.write({"accent-color": "pink", "color-scheme": "prefer-dark"})
        before = self.snapshot()
        self.app.apply(style=personal)
        self.create_multi_entry(personal)
        self.desktop.write({"gtk-theme": self.core.theme_name("pink", True, "soft")})
        self.assertEqual(self.app.apply(), "ThemeBridge-soft-pink-dark")
        self.assert_single_entry()
        state = self.app.state()
        self.assertEqual(state["selection"], self.core.CATALOG.selection("soft"))
        self.assertEqual(state["before"], before[0])
        self.assertEqual(self.app.css.read_text(), self.app.css_block("soft"))
        self.assertFalse(self.app.migrate())
        self.assertTrue(self.app.restore())
        self.assertEqual(self.snapshot(), before)

    def test_migrate_v1_sync_uses_current_entry_when_last_and_style_disagree(self):
        self.desktop.write({"accent-color": "pink", "color-scheme": "prefer-dark"})
        before = self.snapshot()
        self.app.apply(style="enhanced")
        self.create_multi_entry()
        # 早期同步只改了变体和样式导入。用户随后把主题名切回 last 记录的入口。
        old = self.app.state()
        del old["selection"]
        old.update(style="soft", block=self.app.css_block("soft"))
        self.put(self.app.css, old["block"])
        self.put(self.app.marker, json.dumps(old))
        self.desktop.write({"accent-color": "green"})
        self.assertTrue(self.app.sync())
        self.assertFalse(self.app.sync())
        self.assert_single_entry()
        state = self.app.state()
        self.assertEqual(state["last"], old["last"] | {"gtk-theme": "ThemeBridge-green-dark"})
        self.assertEqual(state["selection"], self.core.CATALOG.selection("enhanced"))
        self.assertEqual(self.app.css.read_text(), self.app.css_block("enhanced"))
        self.assertTrue(self.app.restore())
        self.assertEqual(self.snapshot(), (before[0] | {"accent-color": "green"}, before[1]))

    def test_migrate_v1_external_theme_keeps_previously_synced_variant(self):
        self.desktop.write({"accent-color": "pink", "color-scheme": "prefer-dark"})
        self.app.apply(style="standard")
        self.create_multi_entry()
        old = self.app.state()
        del old["selection"]
        old.update(style="soft", block=self.app.css_block("soft"))
        self.put(self.app.css, old["block"])
        self.put(self.app.marker, json.dumps(old))
        self.desktop.write({"gtk-theme": "External", "accent-color": "teal"})
        current = self.desktop.explicit()
        self.assertTrue(self.app.migrate())
        self.assertEqual(self.desktop.explicit(), current)
        self.assertEqual(self.app.state()["themes"], ["ThemeBridge-soft-teal-dark"])
        self.assertEqual(self.app.state()["selection"], self.core.CATALOG.selection("soft"))
        self.assertFalse(self.app.sync())
        self.assertTrue(self.app.restore())
        self.assertEqual(self.desktop.explicit(), old["before"] | {"gtk-theme": "External",
                                                                  "accent-color": "teal"})

    def test_migrate_v1_rejects_changed_personal_profile_but_allows_restore(self):
        style = self.add_personal_theme()
        self.app.apply(style=style)
        self.create_multi_entry(style)
        theme = self.core.theme_folder() / "harbor.tbtheme"
        self.put(theme, theme.read_text().replace("#10272e", "#142536"))
        self.core.reload_themes()
        before = self.snapshot()
        with self.assertRaisesRegex(RuntimeError, "个人主题已更改"):
            self.app.migrate()
        self.assertEqual(self.snapshot(), before)
        self.assertTrue(self.app.restore())
        self.assertIn("#142536", theme.read_text())

    def select_during_removal(self, choice):
        change_link = self.integration.change_link

        def switch(path, source, target, rollback):
            change_link(path, source, target, rollback)
            if path.name == choice and target is None:
                self.desktop.write({"gtk-theme": choice})

        return patch.object(self.integration, "change_link", switch)

    def test_migrate_v1_restores_links_if_user_switches_during_cleanup(self):
        self.app.apply(style="standard")
        self.create_multi_entry()
        settings, files = self.snapshot()
        choice = self.core.theme_name("pink", True, "soft")
        with self.select_during_removal(choice):
            with self.assertRaisesRegex(RuntimeError, "GTK 主题已改变"):
                self.app.migrate()
        self.assertEqual(self.snapshot(), (settings | {"gtk-theme": choice}, files))
        self.assertTrue(self.app.migrate())
        self.assert_single_entry()
        self.assertTrue(self.app.restore())

    def test_migrate_v1_sync_rechecks_choice_when_retiring_links(self):
        for shared in (False, True):
            with self.subTest(shared=shared):
                self.desktop.write({"accent-color": "green", "color-scheme": "prefer-light"})
                self.app.apply(style="standard")
                self.create_multi_entry()
                if shared:
                    (self.bundle / "gtk-shared").mkdir()
                choice = self.core.theme_name("green", False, "soft")
                with self.select_during_removal(choice):
                    self.assertTrue(self.app.sync(automatic=shared))
                self.assertEqual(self.desktop.current()["gtk-theme"], choice)
                state = self.app.state()
                self.assertEqual(state["themes"], [choice])
                self.assertEqual(state["selection"], self.core.CATALOG.selection("soft"))
                self.assertEqual(list(self.public.iterdir()), [self.public / choice])
                self.integration.gtk_adapter.check_entry(self.app.data, choice, state)
                self.assertTrue(self.app.restore())

    def test_migrate_v1_apply_preserves_concurrent_choice_during_cleanup(self):
        self.desktop.write({"accent-color": "green", "color-scheme": "prefer-light"})
        self.app.apply(style="standard")
        self.create_multi_entry()
        settings, files = self.snapshot()
        choice = self.core.theme_name("green", False, "soft")
        with self.select_during_removal(choice):
            with self.assertRaisesRegex(RuntimeError, "GTK 主题已改变"):
                self.app.apply(style="enhanced")
        self.assertEqual(self.snapshot(), (settings | {"gtk-theme": choice}, files))
        self.assertTrue(self.app.restore())

    def test_migrate_v1_preserves_unlisted_link_and_external_choice(self):
        self.desktop.write({"gtk-theme": "Original", "accent-color": "pink", "color-scheme": "prefer-dark"})
        initial, files = self.snapshot()
        name = self.app.apply(style="soft")
        self.create_multi_entry()
        extra = self.public / "ThemeBridge-personal-backup"
        target = self.bundle / "themes" / name
        extra.symlink_to(target)
        self.desktop.write({"gtk-theme": extra.name, "accent-color": "orange"})
        current = self.desktop.explicit()
        self.assertTrue(self.app.migrate())
        self.assertEqual(self.desktop.explicit(), current)
        self.assertEqual(self.app.state()["themes"], [name])
        self.assertCountEqual(self.public.iterdir(), [self.public / name, extra])
        self.assert_entry_readable(name)
        self.assertEqual(extra.readlink(), target)
        self.assertFalse(self.app.sync())
        self.assertTrue(self.app.restore())
        self.assertEqual(self.snapshot(), (initial | {"gtk-theme": extra.name, "accent-color": "orange"},
                                           files | {extra: target}))

    def test_migrate_v1_rejects_replaced_and_missing_links(self):
        current = self.app.apply(style="soft")
        self.create_multi_entry()
        for name in (current, self.core.theme_name("blue", False, "standard")):
            link = self.public / name
            source = link.readlink()
            for changed in (False, True):
                with self.subTest(name=name, changed=changed):
                    link.unlink()
                    if changed:
                        link.symlink_to(self.bundle / "themes/ThemeBridge-teal")
                    before = self.snapshot()
                    with self.assertRaises(RuntimeError):
                        self.app.migrate()
                    self.assertEqual(self.snapshot(), before)
                    if changed:
                        link.unlink()
                    link.symlink_to(source)
        self.assertTrue(self.app.migrate())
        self.assert_single_entry()
        self.assertTrue(self.app.restore())

    def test_migrate_v1_requires_marker_and_complete_link_list(self):
        self.app.apply(style="soft")
        self.create_multi_entry()
        marker = self.app.marker
        old = self.app.state()
        missing = self.core.theme_name("slate", False, "enhanced")
        names = [name for name in old["themes"] if name != missing]
        for case in ("missing", "incomplete", "duplicate"):
            with self.subTest(case=case):
                if case == "missing":
                    marker.unlink()
                else:
                    entries = names if case == "incomplete" else names + [names[0]]
                    self.put(marker, json.dumps(old | {"themes": entries}))
                before = self.snapshot()
                with self.assertRaises(RuntimeError):
                    self.app.migrate()
                self.assertEqual(self.snapshot(), before)
        self.put(marker, json.dumps(old))
        self.assertTrue(self.app.migrate())
        self.assert_single_entry()
        self.assertTrue(self.app.restore())

    def test_migrate_v1_rolls_back_partial_cleanup_and_failed_publication(self):
        personal = self.add_personal_theme()
        self.desktop.write({"accent-color": "teal", "color-scheme": "prefer-dark"})
        original = self.snapshot()
        self.app.apply(style=personal)
        self.create_multi_entry(personal)
        self.desktop.write({"gtk-theme": self.core.theme_name("teal", True, "standard")})
        before = self.snapshot()
        unlink = Path.unlink
        removed = []

        def interrupt(path, *args, **kwargs):
            unlink(path, *args, **kwargs)
            if path.parent == self.public:
                removed.append(path)
                if len(removed) == 31:
                    raise KeyboardInterrupt

        with patch.object(Path, "unlink", interrupt), self.assertRaises(KeyboardInterrupt):
            self.app.migrate()
        self.assertEqual(len(removed), 31)
        self.assertEqual(self.snapshot(), before)
        self.check_failed_publish(self.app.migrate)
        self.assertTrue(self.app.migrate())
        self.assert_single_entry()
        self.assertEqual(self.app.state()["selection"], self.core.CATALOG.selection("standard"))
        self.assertTrue(self.app.restore())
        self.assertEqual(self.snapshot(), original)

    def create_legacy(self, style="soft"):
        from themebridge import APP_ID
        app = self.app
        runtime = app.runtime
        self.put(runtime / "bin/themebridge", "旧版管理器")
        for name in self.core.THEMES:
            theme = runtime / "themes" / name
            self.put(theme / "gtk-3.0/gtk.css")
            link = app.data / "themes" / name
            link.parent.mkdir(exist_ok=True)
            link.symlink_to(theme)
        self.put(self.launcher, (
            "[Desktop Entry]\nType=Application\nName=ThemeBridge\nName[zh_CN]=ThemeBridge 主题桥\n"
            f'Exec="{runtime}/bin/themebridge" gui\nIcon={runtime}/assets/{APP_ID}.svg\n'
            "Categories=Settings;DesktopSettings;\n"
        ))
        for path, text in app.files(dict(root=runtime, bundle=runtime)).items():
            self.put(path, text)
        with patch.object(self.integration, "BUNDLE", runtime):
            block = app.css_block(style)
        self.put(app.css, block + "/* 我的样式 */\n")
        self.desktop.write({"accent-color": "pink", "color-scheme": "prefer-dark"})
        last = {"gtk-theme": self.core.theme_name("pink", True, style)}
        record = dict(version=2, config=str(app.config), before=self.desktop.explicit(), last=last,
                      css_existed=True, block=block, style=style,
                      files=self.integration.manifest(runtime))
        self.put(runtime / self.integration.LEGACY_MARKER, json.dumps(record))
        self.desktop.write(last)
        return record

    def test_upgrade_keeps_enhanced_until_explicit_switch(self):
        self.desktop.write({"gtk-theme": "Previous"})
        record = self.create_legacy(style="enhanced")
        self.assertEqual(record["last"]["gtk-theme"], "ThemeBridge-pink-dark")
        self.assertTrue(self.app.migrate())
        self.assert_single_entry()
        self.assertTrue(self.app.autostart.is_file())
        self.assertEqual(self.app.apply(), "ThemeBridge-pink-dark")
        self.assertEqual(self.app.state()["style"], "enhanced")
        self.assertIn("/themes/ThemeBridge-blue/gtk-4.0/", self.app.css.read_text())
        self.desktop.write({"accent-color": "teal"})
        self.assertTrue(self.app.sync())
        self.assertEqual(self.desktop.current()["gtk-theme"], "ThemeBridge-teal-dark")
        before = self.snapshot()
        with patch.object(self.desktop, "write", side_effect=RuntimeError("设置已锁定")):
            with self.assertRaisesRegex(RuntimeError, "设置已锁定"):
                self.app.apply(style="standard")
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.app.apply(style="standard"), "ThemeBridge-standard-teal-dark")
        self.assertIn("/themes/ThemeBridge-standard-blue/gtk-4.0/", self.app.css.read_text())
        self.assertTrue(self.app.restore())
        self.assertEqual(self.desktop.explicit(), record["before"] | {"accent-color": "teal"})
        self.assertEqual(self.app.css.read_text(), "/* 我的样式 */\n")

    def test_explicit_migration_preserves_choices_and_restore_point(self):
        self.desktop.write({"gtk-theme": "之前的主题"})
        dev = self.launcher.with_suffix(".Devel.desktop")
        self.put(dev, "开发版入口")
        record = self.create_legacy()
        self.put(self.app.css, self.app.css.read_text() + OLD_IMPORT)
        self.desktop.write({"accent-color": "teal"})
        before = self.snapshot()
        for action in (self.app.apply, self.app.restore, self.app.sync):
            with self.assertRaisesRegex(RuntimeError, "migrate"):
                action()
            self.assertEqual(self.snapshot(), before)
        with patch.object(self.desktop, "write", side_effect=AssertionError):
            self.assertTrue(self.app.migrate())
            self.assertFalse(self.app.migrate())
        self.assertEqual(self.desktop.explicit(), before[0])
        self.assertEqual(self.app.state()["before"], record["before"])
        self.assertEqual(self.app.state()["last"], record["last"])
        self.assert_single_entry()
        self.assertNotIn("\n" + OLD_IMPORT, self.app.css.read_text())
        self.assertEqual(list(self.app.runtime.iterdir()), [self.app.marker])
        self.assertFalse(self.launcher.exists())
        self.assertEqual(dev.read_text(), "开发版入口")
        self.assertIn(str(self.app.executable), self.app.autostart.read_text())
        self.assertIn(str(self.bundle / "qt"), self.app.environment.read_text())
        self.assertTrue(self.app.sync())
        self.assertEqual(self.desktop.current()["gtk-theme"], "ThemeBridge-soft-teal-dark")
        self.app.restore()
        self.assertEqual(self.desktop.explicit(), record["before"] | {"accent-color": "teal"})
        self.assertEqual(self.app.css.read_text(), "/* 我的样式 */\n" + OLD_IMPORT)
        self.assertFalse(self.app.runtime.exists())

    def test_migration_refuses_modified_files_and_rolls_back_on_failure(self):
        self.create_legacy()
        for path in (self.launcher, self.app.environment, self.app.runtime / "bin/themebridge"):
            original = path.read_text()
            self.put(path, "用户修改")
            before = self.snapshot()
            with self.assertRaises(RuntimeError):
                self.app.migrate()
            self.assertEqual(self.snapshot(), before)
            self.put(path, original)
        before = self.snapshot()
        write = self.integration.write

        def fail_cleanup(path, text):
            if path == self.launcher:
                raise OSError("无法移除旧版入口")
            write(path, text)

        with patch.object(self.integration, "write", fail_cleanup):
            with self.assertRaisesRegex(OSError, "无法移除"):
                self.app.migrate()
        self.assertEqual(self.snapshot(), before)
        self.assertTrue(self.app.migrate())
        self.assertTrue(self.app.autostart.is_file())

    def test_migration_keeps_edits_to_legacy_marker_during_staging(self):
        record = self.create_legacy()
        marker = self.app.runtime / self.integration.LEGACY_MARKER
        changed = json.dumps(record | {"style": "standard"})
        settings, files = self.snapshot()
        move = self.integration.move

        def edit_and_move(source, target, rollback):
            if source == self.app.runtime:
                self.put(marker, changed)
            move(source, target, rollback)

        with patch.object(self.integration, "move", edit_and_move):
            with self.assertRaisesRegex(RuntimeError, "旧版安装记录已改变"):
                self.app.migrate()
        files[marker] = changed.encode(), files[marker][1]
        self.assertEqual(self.snapshot(), (settings, files))

    def test_damaged_restore_data_prevents_migration(self):
        record = self.create_legacy()
        del record["before"]["gtk-theme"]
        self.put(self.app.runtime / self.integration.LEGACY_MARKER, json.dumps(record))
        before = self.snapshot()
        with self.assertRaisesRegex(RuntimeError, "恢复记录"):
            self.app.migrate()
        self.assertEqual(self.snapshot(), before)

    def test_added_file_is_never_removed_with_integration_data(self):
        self.app.apply()
        self.put(self.app.runtime / "notes", "个人文件")
        before = self.snapshot()
        for action in self.app.apply, self.app.restore:
            with self.assertRaisesRegex(RuntimeError, "本地修改"):
                action()
            self.assertEqual(self.snapshot(), before)


    def takeover_conflict(self):
        path = self.app.environment.with_name("99-z-user.conf")
        self.put(path, 'GTK_THEME=Adwaita\nGTK3_MODULES="other:/my modules/lib.so"\n'
                       'QT_STYLE_OVERRIDE=Fusion\nQT_QUICK_CONTROLS_STYLE=Basic\n'
                       'QML2_IMPORT_PATH="/third party/qml"\nQT_SCALE_FACTOR=1.5\n')
        return path

    def test_takeover_cancel_confirm_reapply_and_restore_current_user_settings(self):
        conflict = self.takeover_conflict()
        self.put(self.app.css, "/* 个人样式 */\r\n")
        before = self.snapshot()
        request = self.app.preflight(style="soft")
        self.assertTrue(request.needs_confirmation)
        self.assertTrue(request.login_changed)
        self.assertEqual(request.operation, "apply")
        self.assertNotIn("third party", repr(request))
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.app.preflight(style="soft"), request)
        with self.assertRaises(self.integration.ConfirmationRequired) as error:
            self.app.apply(style="soft")
        self.assertFalse(error.exception.changed)
        self.assertEqual(error.exception.plan, request)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.app.apply(style="soft", confirmation=request.token), request.target)
        self.assert_single_entry()
        state = self.app.state()
        self.assertEqual(state["gtk_login"], "zz-themebridge-gtk3.conf")
        self.assertTrue(state["gtk_clear_theme"])
        self.assertEqual(state["qt_login"], "zz-themebridge.conf")
        self.assertFalse(self.app.environment.exists())
        self.assertFalse(self.app.gtk3_environment.exists())
        gtk = self.integration.gtk_adapter._generated(self.app.config)
        qt = self.integration.qt_adapter._generated(conflict.parent)
        self.assertEqual(gtk["GTK_THEME"], "")
        self.assertTrue(gtk["GTK3_MODULES"].endswith(":other:/my modules/lib.so"))
        self.assertEqual(qt["QT_STYLE_OVERRIDE"], "ThemeBridgeQt")
        self.assertTrue(qt["QML2_IMPORT_PATH"].endswith(":/third party/qml"))
        self.assertEqual(qt["QT_SCALE_FACTOR"], "1.5")
        after = self.snapshot()
        again = self.app.preflight(style="soft")
        self.assertFalse(again.needs_confirmation)
        self.assertFalse(again.login_changed)
        self.app.apply(style="soft")
        self.assertEqual(self.snapshot(), after)
        edited = conflict.read_text().replace("Fusion", "Other")
        self.put(conflict, edited)
        self.assertTrue(self.app.restore())
        self.assertEqual(conflict.read_text(), edited)
        self.assertEqual(self.integration.qt_adapter._generated(conflict.parent)["QT_STYLE_OVERRIDE"], "Other")
        self.assertEqual(self.integration.gtk_adapter._generated(self.app.config)["GTK_THEME"], "Adwaita")
        self.put(conflict, before[1][conflict][0].decode())
        self.assertEqual(self.snapshot(), before)

    def test_takeover_confirmation_bound_to_original_inputs_and_intent(self):
        conflict = self.takeover_conflict()
        original = self.app.preflight(style="soft")

        def reject(style="soft"):
            unchanged = self.snapshot()
            with self.assertRaises(self.integration.ConfirmationRequired) as error:
                self.app.apply(style=style, confirmation=original.token)
            self.assertTrue(error.exception.changed)
            self.assertNotEqual(error.exception.plan.token, original.token)
            self.assertEqual(self.snapshot(), unchanged)

        reject("standard")
        with patch.dict(os.environ, QT_STYLE_OVERRIDE="hidden"):
            reject()
        with patch.dict(os.environ, XDG_SESSION_ID="new-session"):
            reject()
        initial = conflict.read_text()
        self.put(conflict, initial.replace("Fusion", "Other"))
        reject()
        self.put(conflict, initial)
        self.put(self.app.css, "/* 保留新改动 */")
        reject()
        self.app.css.unlink()
        self.desktop.write({"accent-color": "orange"})
        reject()
        conflict.unlink()
        reject()
        clean = self.app.preflight(style="soft")
        self.assertFalse(clean.needs_confirmation)
        self.app.apply(style="soft", confirmation=clean.token)
        self.assertTrue(self.app.restore())

    def test_takeover_migration_and_apply_need_independent_consent(self):
        self.assertIsNone(self.app.preflight(migrate=True))
        self.app.apply(style="soft")
        self.create_multi_entry()
        self.takeover_conflict()
        self.desktop.write({"gtk-theme": "External"})
        before = self.snapshot()
        migrate = self.app.preflight(migrate=True)
        apply = self.app.preflight(style="soft")
        self.assertTrue(migrate.needs_confirmation)
        self.assertEqual(migrate.operation, "migrate")
        self.assertFalse(any(x.source == "desktop" for x in migrate.issues))
        self.assertTrue(any(x.source == "desktop" for x in apply.issues))
        for token in (None, apply.token):
            with self.assertRaises(self.integration.ConfirmationRequired):
                self.app.migrate(confirmation=token)
            self.assertEqual(self.snapshot(), before)
        self.assertTrue(self.app.migrate(confirmation=migrate.token))
        self.assertEqual(self.desktop.current()["gtk-theme"], "External")
        self.assertFalse(self.app.sync(automatic=True))
        self.assertTrue(self.app.restore())
        self.assertEqual(self.desktop.current()["gtk-theme"], "External")

    def test_takeover_login_replacement_failure_and_restore_retry(self):
        self.app.apply(style="soft")
        conflict = self.takeover_conflict()
        request = self.app.preflight(style="enhanced")
        before = self.snapshot()
        write = self.integration.write

        def interrupt(path, text):
            write(path, text)
            if path == failed_path and text is None:
                raise OSError("模拟部分撤下失败")

        failed_path = self.app.environment
        with patch.object(self.integration, "write", interrupt), self.assertRaisesRegex(OSError, "部分撤下"):
            self.app.apply(style="enhanced", confirmation=request.token)
        self.assertEqual(self.snapshot(), before)
        self.app.apply(style="enhanced", confirmation=request.token)
        after = self.snapshot()
        failed_path = conflict.with_name(self.app.state()["gtk_login"])
        with patch.object(self.integration, "write", interrupt), self.assertRaisesRegex(OSError, "部分撤下"):
            self.app.restore()
        self.assertEqual(self.snapshot(), after)
        self.assertTrue(self.app.restore())
        self.assertFalse(self.app.restore())
        self.assertEqual(list(conflict.parent.iterdir()), [conflict])

    def test_takeover_combined_expansion_detects_cross_framework_override(self):
        # 各适配器单独预检时变量尚未同时存在。合并后 Qt 样式会触发第三方强制 GTK 主题。
        self.put(self.app.environment.with_name("zzz.conf"), 'GTK_THEME="${QT_STYLE_OVERRIDE:+Adwaita}"\n')
        original = self.snapshot()
        with self.assertRaisesRegex(RuntimeError, "组合登录配置.*GTK_THEME"):
            self.app.preflight()
        self.assertEqual(self.snapshot(), original)

    def test_takeover_external_selection_while_writing_is_not_overridden(self):
        self.app.apply(style="soft")
        saved, files = self.snapshot()
        write = self.integration.write

        def change(path, text):
            write(path, text)
            if path == self.app.css:
                self.desktop.write({"gtk-theme": "External"})

        with patch.object(self.integration, "write", change), self.assertRaisesRegex(RuntimeError, "GTK 主题已改变"):
            self.app.apply(style="enhanced")
        self.assertEqual(self.snapshot(), (saved | {"gtk-theme": "External"}, files))
        self.assertFalse(self.app.sync(automatic=True))
        with self.assertRaises(self.integration.ConfirmationRequired):
            self.app.apply(style="enhanced")
        self.assertTrue(self.app.restore())
        self.assertEqual(self.desktop.current()["gtk-theme"], "External")

    def test_takeover_watcher_requires_the_original_launcher_and_login(self):
        self.app.apply(style="soft")
        self.desktop.write({"accent-color": "teal"})
        for path in (self.app.autostart, self.app.gtk3_environment):
            original = path.read_text()
            self.put(path, "外部修改")
            snapshot = self.snapshot()
            self.assertFalse(self.app.sync(automatic=True))
            self.assertEqual(self.snapshot(), snapshot)
            self.put(path, original)
        self.assertTrue(self.app.sync(automatic=True))
        self.assertTrue(self.app.restore())


if __name__ == "__main__":
    unittest.main()
