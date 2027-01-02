# SPDX-License-Identifier: GPL-3.0-or-later
"""用真实文件选择器复核 GTK 3 模板局部失配及正常恢复。"""
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

from tools.visual.workspace.replay.session import private_desktop

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "engines/themebridge-gtk/src/pressed.c"

# 仅在本测试的模块编译单元模拟版本、丢失符号与变形。真实 GTK 和其余控件不变。
FIXTURE = """
#define _GNU_SOURCE
#include <gtk/gtk.h>
#if defined(UNKNOWN_VERSION)
#define gtk_get_minor_version() 99
#endif
#if defined(MISSING_SYMBOL)
extern GObject *test_missing_child(GtkWidget *, GType, const gchar *);
#define gtk_widget_get_template_child test_missing_child
#else
GObject *changed_child(GtkWidget *widget, GType type, const gchar *key) __attribute__((weak));
GObject *changed_child(GtkWidget *widget, GType type, const gchar *key)
{
#if defined(UNKNOWN_VERSION)
    g_printerr("不支持的版本调用了模板入口");
    return NULL;
#elif defined(WRONG_COLUMN)
    if (g_str_equal(key, "list_name_column")) {
        GObject *column = g_object_get_data(G_OBJECT(widget), "unrelated-column");
        if (!column) {
            column = g_object_ref_sink(G_OBJECT(gtk_tree_view_column_new()));
            g_object_set_data_full(G_OBJECT(widget), "unrelated-column", column, g_object_unref);
        }
        return column;
    }
#elif defined(MISSING_SIDEBAR)
    if (g_str_equal(key, "browse_widgets_hpaned"))
        return NULL;
#endif
    return gtk_widget_get_template_child(widget, type, key);
}
#define gtk_widget_get_template_child changed_child
#endif
"""

PROBE = """
import gi, sys
gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk

case = sys.argv[1]
settings = Gtk.Settings.get_default()
settings.set_property("gtk-enable-animations", False)
settings.set_property("gtk-font-name", "Sans 8")
settings.set_property("gtk-theme-name", "HighContrast")
prefs = Gio.Settings.new("org.gtk.Settings.FileChooser")
default = prefs.get_int("sidebar-width")
dialog = Gtk.FileChooserDialog(action=Gtk.FileChooserAction.OPEN)
chooser = next(c for c in dialog.get_content_area().get_children() if isinstance(c, Gtk.FileChooserWidget))
def child(name):
    return chooser.get_template_child(Gtk.FileChooserWidget, name)
label = child("list_name_renderer")
split = child("browse_widgets_hpaned")
preview = Gtk.TreeView(model=Gtk.ListStore(str))
preview.set_grid_lines(Gtk.TreeViewGridLines.HORIZONTAL)
dialog.set_preview_widget(preview)
dialog.set_preview_widget_active(True)
dialog.show_all()

def wait():
    loop = GLib.MainLoop()
    GLib.timeout_add(180, loop.quit)
    loop.run()

wait()
assert label.get_padding() == (2, 2)
natural = split.get_child1().get_preferred_width()[1]
assert 0 < natural < default, (natural, default)
for theme in ("ThemeBridge-pink", "HighContrast", "ThemeBridge-soft-pink"):
    settings.set_property("gtk-theme-name", theme)
    wait()
    assert preview.get_style_context().has_class("themebridge-row-lines")
    active = theme.startswith("ThemeBridge")
    pad = 0 if active and case in ("MATCHING", "MISSING_SIDEBAR") else 2
    width = split.get_child1().get_preferred_width()[1] if active and case in ("MATCHING", "WRONG_COLUMN") else default
    assert label.get_padding() == (pad, pad), (case, theme, label.get_padding())
    assert split.get_position() == width, (case, theme, split.get_position(), width)
dialog.hide()
assert prefs.get_int("sidebar-width") == default
dialog.destroy()
"""


class Gtk3ChooserCompatibility(unittest.TestCase):
    def test_template_paths_and_recovery(self):
        if not (ROOT/"build/bundle/themes/ThemeBridge-pink").is_dir() or any(
                not shutil.which(tool) for tool in ("cc", "pkg-config", "xvfb-run", "Xvfb", "xauth", "dbus-run-session")):
            self.skipTest("需要 GTK 3 主题构建、编译器和 Xvfb")
        flags = subprocess.check_output(["pkg-config", "--cflags", "--libs", "gtk+-3.0"], text=True)
        for case, reason in (("MATCHING", ""), ("WRONG_COLUMN", "文件名列"), ("MISSING_SIDEBAR", "侧栏"),
                             ("UNKNOWN_VERSION", "GTK 3.99"), ("MISSING_SYMBOL", "gtk_widget_get_template_child")):
            with self.subTest(case=case), tempfile.TemporaryDirectory(dir=ROOT/"build") as folder:
                fixture = Path(folder)/"fixture.h"
                fixture.write_text(FIXTURE)
                module = Path(folder)/"libcase.so"
                subprocess.run(["cc", "-std=c11", "-fPIC", "-shared", "-Wno-deprecated-declarations",
                                "-D" + case, "-include", fixture, SOURCE, "-o", module,
                                *shlex.split(flags), "-ldl"], cwd=ROOT, check=True)
                with private_desktop() as (env, prefix):
                    env.update(GTK3_MODULES=str(module), XDG_DATA_DIRS=f"{ROOT / 'build/bundle'}:/usr/share",
                               GSETTINGS_BACKEND="memory")
                    run = subprocess.run([*prefix, sys.executable, "-B", "-c", PROBE, case],
                                         env=env, cwd=ROOT, capture_output=True, text=True, timeout=40)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertNotIn("CRITICAL", run.stderr)
                self.assertNotIn("undefined symbol", run.stderr)
                self.assertNotIn("不支持的版本调用了模板入口", run.stderr)
                messages = [line for line in run.stderr.splitlines() if "ThemeBridge GTK" in line]
                self.assertEqual(len(messages), int(bool(reason)), run.stderr)
                if reason:
                    self.assertIn(reason, messages[0])
