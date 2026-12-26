# SPDX-License-Identifier: GPL-3.0-or-later
"""Integration test on a private GSettings keyfile. Requires a built bundle."""
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "bin/themebridge"


@unittest.skipUnless((ROOT / "build/bundle/tokens.json").is_file(), "build first")
class SessionTest(unittest.TestCase):
    def test_sync_restore_across_processes(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, HOME=tmp, XDG_CONFIG_HOME=tmp + "/cfg", XDG_CACHE_HOME=tmp + "/cache",
                       XDG_DATA_HOME=tmp + "/data", XDG_STATE_HOME=tmp + "/state",
                       GSETTINGS_BACKEND="keyfile", DBUS_SESSION_BUS_ADDRESS="disabled:")
            def run(*args):
                return subprocess.check_output(args, cwd=tmp, env=env, text=True, timeout=12)

            def setting(op, key, *args):
                return run("gsettings", op, "org.gnome.desktop.interface", key, *args).strip()

            def wait_for(name):
                for _ in range(60):
                    if setting("get", "gtk-theme") == repr(name):
                        return
                    time.sleep(0.06)
                self.fail(f"GTK did not switch to {name}")

            initial = setting("get", "gtk-theme")
            run(CLI, "apply", "--accent", "pink", "--scheme", "prefer-dark")
            self.assertIn("ThemeBridge-pink-dark", run(CLI, "status"))
            installed = Path(tmp) / "data/themebridge/bin/themebridge"
            self.assertIn("soft", run(installed, "styles"))
            run(installed, "apply", "--style", "soft")
            wait_for("ThemeBridge-soft-pink-dark")
            watcher = subprocess.Popen([installed, "watch"], cwd=tmp, env=env)
            try:
                setting("set", "accent-color", "green")
                wait_for("ThemeBridge-soft-green-dark")
                setting("set", "color-scheme", "prefer-light")
                wait_for("ThemeBridge-soft-green")
                run(installed, "restore")
                self.assertEqual(watcher.wait(timeout=5), 0)
            finally:
                if watcher.poll() is None:
                    watcher.terminate()
                    watcher.wait(timeout=5)
            self.assertEqual(setting("get", "gtk-theme"), initial)
            self.assertEqual(setting("get", "accent-color"), "'green'")
            self.assertFalse(installed.exists())
