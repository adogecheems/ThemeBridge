#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Manage one user's QtAdwaita installation and four Qt session variables."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

project = Path(__file__).resolve().parent
data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
target = data / "QtAdwaita"
conf = config / "environment.d/98-qtadwaita.conf"
marker = ".qtadwaita-installed.json"
styles = {"QT_STYLE_OVERRIDE": "QtAdwaita", "QT_QUICK_CONTROLS_STYLE": "QtAdwaita"}
search = {"QT_PLUGIN_PATH": [str(target / "qt6"), str(target / "qt5")],
          "QML_IMPORT_PATH": [str(target / "qml")]}
keys = {*styles, *search}


def manifest(root):
    contents = {}
    for path in root.rglob("*"):
        if path.is_symlink():
            raise SystemExit(f"Unexpected symlink in installation: {path}")
        if path.is_file() and path != root / marker:
            contents[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return contents


def managed_install():
    if target.is_symlink() or conf.is_symlink():
        raise SystemExit("Refusing to replace a symbolic link.")
    if not target.exists() and not conf.exists():
        return None
    if not (target / marker).is_file():
        raise SystemExit(f"An unmanaged installation already exists at {target} or {conf}.")
    state = json.loads((target / marker).read_text())
    if (manifest(target) != state["files"] or not conf.is_file()
            or conf.read_text() != state["conf"]):
        raise SystemExit(f"Files in {target} or {conf} have changed. Preserving local edits.")
    return state


def session_env():
    raw = subprocess.check_output(["systemctl", "--user", "show-environment", "-o", "json"])
    current = json.loads(raw)
    return {key: current.get(key) for key in keys}


def in_session(values):
    if not values:
        return
    subprocess.run(["dbus-update-activation-environment", "--systemd",
                    *(f"{key}={value or ''}" for key, value in values.items())], check=True)
    missing = [key for key, value in values.items() if value is None]
    if missing:
        subprocess.run(["systemctl", "--user", "unset-environment", *missing], check=True)


def install(old, current):
    if not target.is_absolute() or any(x in str(target) for x in ':\n"$\\'):
        raise SystemExit("XDG_DATA_HOME must be an absolute, plain path.")
    lines = ["# Managed by QtAdwaita/install.py"]
    active = styles.copy()
    for key, paths in search.items():
        prefix = ":".join(paths)
        lines.append(f'{key}="{prefix}' + "${" + key + ":+:$" + key + '}"')
        inherited = (current.get(key) or "").split(":")
        active[key] = ":".join(paths + [p for p in inherited if p and p not in paths])
    lines.extend(f"{key}={value}" for key, value in styles.items())
    settings = "\n".join(lines) + "\n"
    previous = old["previous"] if old and old["previous"] else current
    data.mkdir(parents=True, exist_ok=True)
    conf.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=data, prefix=".QtAdwaita-") as tmp:
        stage = Path(tmp) / "new"
        for part in ("qt5", "qt6", "qml"):
            shutil.copytree(project / "build" / part, stage / part)
        for name in ("qt5/styles/libqtadwaita5.so", "qt6/styles/libqtadwaita6.so",
                     "qml/QtAdwaita/Theme/libqtadwaitatheme.so", "qml/QtAdwaita/qmldir"):
            if not (stage / name).is_file():
                raise SystemExit(f"Missing {name}, run ./build.sh first.")
        state = {"previous": previous, "active": active,
                 "files": manifest(stage), "conf": settings}
        (stage / marker).write_text(json.dumps(state, indent=2))
        with tempfile.NamedTemporaryFile(mode="w", dir=conf.parent, delete=False) as out:
            out.write(settings)
        backup = Path(tmp) / "old"
        try:
            if old:
                target.rename(backup)
            stage.rename(target)
            Path(out.name).replace(conf)
        except BaseException:
            if not stage.exists():
                target.rename(stage)
            if backup.exists():
                backup.rename(target)
            Path(out.name).unlink(missing_ok=True)
            raise
    print(f"Installed {target} and {conf}")
    if current:
        in_session(active)


def remove(old, current):
    if not old:
        return
    if current and old["previous"]:
        in_session({key: old["previous"][key] for key in keys
                    if current[key] == old["active"][key]})
    conf.unlink()
    shutil.rmtree(target)
    print(f"Removed {target} and {conf}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--remove", action="store_true", help="restore the previous user environment")
    parser.add_argument("--offline", action="store_true", help="only manage files, skip D-Bus and systemd")
    args = parser.parse_args()
    old = managed_install()
    current = {} if args.offline else session_env()
    (remove if args.remove else install)(old, current)
