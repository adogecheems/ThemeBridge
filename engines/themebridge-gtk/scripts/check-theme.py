#!/usr/bin/env python3
"""Load both theme names and both variants with the actual GTK parsers."""
from pathlib import Path
import os
import subprocess
import sys
import gi


def check(version):
    gi.require_version("Gtk", version)
    from gi.repository import Gtk

    root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "themes"
    errors = []
    for name in ("themebridge-gtk", "themebridge-gtk-dark"):
        for css in ("gtk.css", "gtk-dark.css"):
            path = root / name / ("gtk-" + version) / css
            provider = Gtk.CssProvider()
            provider.connect("parsing-error", lambda _, section, err: errors.append(str(err)))
            provider.load_from_path(str(path))
            print(path)
    if errors:
        raise SystemExit("\n".join(sorted(set(errors))))


if __name__ == "__main__":
    if len(sys.argv) == 1:
        for api in ("3.0", "4.0"):
            subprocess.run([sys.executable, __file__, api], check=True)
    else:
        check(sys.argv[1])
