# SPDX-License-Identifier: GPL-3.0-or-later
"""Render a draft in a separate libadwaita process with its own style manager."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from gi.repository import Gdk, GLib, Gtk

from .core import BUNDLE, STYLES, prepare_theme
from .preview import SAMPLES


class Thumbnails:
    """Cache only for this window. Never write previews into an installed bundle."""

    def __init__(self, changed):
        self.changed = changed
        self.cache = tempfile.TemporaryDirectory(prefix="themebridge-cards-")
        self.root = Path(self.cache.name)
        self.key = None
        self.process = None
        self.source = 0
        self.pending = {}
        self.images = {}

    def request(self, accent, dark, selected):
        if self.key == (accent, dark):
            return
        self.cancel()
        self.key = accent, dark
        self.images.clear()
        self.pending.clear()
        for style in dict.fromkeys((selected, *STYLES)):
            try:
                folder = prepare_theme(BUNDLE, self.root, accent, dark, style, overlay_only=True)
                css = folder / "gtk-4.0"
                available = all(path.is_file() and path.stat().st_size for path in
                                (css / "accent-widgets.css", css / "tokens.css"))
            except OSError:
                continue
            if available:
                self.pending[style] = folder
        self.read_ready()
        if self.pending:
            self.source = GLib.timeout_add(60, self.start)

    def start(self):
        accent, dark = self.key
        env = os.environ.copy()
        for key in ("GTK_THEME", "GTK_MODULES", "GTK_DEBUG", "GTK4_MODULES"):
            env.pop(key, None)
        # libadwaita reads the system accent at initialization. Scope the
        # override to this batch, independently of the manager and GNOME.
        env.update(XDG_CONFIG_HOME=str(self.root / "config"), XDG_DATA_HOME=str(self.root),
                   XDG_CACHE_HOME=str(self.root / "cache"), GSETTINGS_BACKEND="memory",
                   GTK_A11Y="none", GSK_RENDERER="cairo", GDK_DISABLE="gl,vulkan",
                   ADW_DEBUG_ACCENT_COLOR=accent, GDK_SCALE="2")
        font = Gtk.Settings.get_default().get_property("gtk-font-name")
        cmd = [sys.executable, "-B", SAMPLES / "thumbnail.py", self.root, font,
               "dark" if dark else "light", *self.pending.values()]
        try:
            self.process = subprocess.Popen(cmd, env=env)
        except OSError:
            self.source = 0
            self.pending.clear()
            self.changed()
        else:
            self.deadline = time.monotonic() + 12
            self.source = GLib.timeout_add(40, self.poll)
        return GLib.SOURCE_REMOVE

    def read_ready(self):
        for style, folder in tuple(self.pending.items()):
            # The worker publishes the full size last, once both PNGs are complete.
            name = folder.name
            full = self.root / f"{name}.png"
            if not full.is_file():
                continue
            try:
                self.images[style] = (Gdk.Texture.new_from_filename(str(full)),
                                      Gdk.Texture.new_from_filename(str(self.root / f"{name}-small.png")))
            except GLib.Error:
                full.unlink(missing_ok=True)
            else:
                del self.pending[style]

    def poll(self):
        if self.process.poll() is not None or time.monotonic() > self.deadline:
            self.source = 0
            self.cancel()
            self.read_ready()
            self.pending.clear()
            self.changed()
            return GLib.SOURCE_REMOVE
        before = len(self.images)
        self.read_ready()
        if len(self.images) != before:
            self.changed()
        return GLib.SOURCE_CONTINUE

    def cancel(self):
        if self.source:
            GLib.source_remove(self.source)
            self.source = 0
        if self.process is not None:
            if self.process.poll() is None:
                self.process.kill()
                self.process.wait()
            self.process = None

    def close(self):
        self.cancel()
        self.cache.cleanup()
