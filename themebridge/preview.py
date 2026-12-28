# SPDX-License-Identifier: GPL-3.0-or-later
"""Launch isolated native windows for a draft ThemeBridge appearance."""
import atexit
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import gi

from .core import ACCENTS, CATALOG, FRAMEWORKS, Desktop, check_engine, components, prepare_theme, theme_name
from .engines import QT_STYLE, REGISTRY
from .integration import INTEGRATION_VERSION, MARKER

SAMPLES = Path(__file__).resolve().parent / "samples"


class _Window(subprocess.Popen):
    """The CLI waits, while the GUI polls. Both paths own the same sandbox."""
    def __init__(self, cmd, env, sandbox):
        self.sandbox = sandbox
        super().__init__(cmd, env=env)
        atexit.register(self._close)

    def _finished(self, code):
        if code is not None and self.sandbox is not None:
            atexit.unregister(self._close)
            self.sandbox.cleanup()
            self.sandbox = None
        return code

    def wait(self, timeout=None):
        return self._finished(super().wait(timeout))

    def poll(self):
        return self._finished(super().poll())

    def _close(self):
        if self.poll() is None:
            self.terminate()
            try:
                self.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.kill()
                self.wait()


def _command(bundle, framework, required):
    target = REGISTRY[framework]
    target.require("preview")
    if target.preview in ("gtk3", "gtk4"):
        version = target.preview[-1]
        if version + ".0" not in gi.Repository.get_default().enumerate_versions("Gtk"):
            raise RuntimeError(f"找不到 GTK {version} 的 Python 绑定。")
        cmd = [sys.executable, SAMPLES / "reading.py", version]
    elif target.preview == "quick":
        qml = shutil.which("qml6")
        if not qml:
            raise RuntimeError("未找到 qml6，请安装 Qt 6 声明式工具。")
        cmd = [qml, SAMPLES / "Reading.qml"]
    elif target.preview == "widgets":
        cmd = [bundle / target.sample]
    else:
        raise RuntimeError(f"没有可用的预览程序：{target.name}")
    if not required.is_file() or not all(Path(p).is_file() for p in cmd[:2]):
        raise RuntimeError(f"{FRAMEWORKS[framework]} 的预览文件不完整，请重新构建主题。")
    return cmd


def write_preview_selection(data, style):
    """仅在预览专属目录内写入当前变体，不复制恢复记录或其他主题。"""
    path = data / "themebridge" / MARKER
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dict(version=INTEGRATION_VERSION, selection=CATALOG.selection(style))))


def launch(bundle: Path, framework: str, accent: str, dark: bool,
           style: str = CATALOG.default) -> subprocess.Popen:
    """Start one sample. Its settings, assets and runtime never override the parent."""
    if framework not in FRAMEWORKS:
        raise RuntimeError(f"不支持的预览框架：{framework}")
    bundle = Path(bundle).resolve()
    if accent not in ACCENTS:
        raise RuntimeError(f"无效的强调色：{accent}")
    check_engine(bundle, style)
    target = REGISTRY[framework]
    provider = target.require("preview")
    if provider == "gtk":
        required = components(bundle, accent, dark, style)[framework]
    elif provider == "qt":
        required = bundle / target.files[0]
    else:
        raise RuntimeError(f"没有可用的预览程序：{target.name}")
    cmd = _command(bundle, framework, required)
    desktop = Desktop()
    font = desktop.ui.get_value("font-name").print_(False)
    animations = desktop.ui.get_value("enable-animations").print_(False)
    contrast = desktop.high_contrast
    # Use the same file-backed GSettings in all processes. Keep XDG_RUNTIME_DIR
    # and HOME so the compositor can still authenticate the preview window.
    sandbox = tempfile.TemporaryDirectory(prefix="themebridge-preview-")
    root = Path(sandbox.name)
    try:
        gtk_setting = ""
        if provider == "gtk":
            name = theme_name(accent, dark, style)
            prepare_theme(bundle, root / "data", accent, dark, style)
            gtk_setting = f"gtk-theme='{name}'\n"
        elif provider == "qt":
            write_preview_selection(root / "data", style)
        keyfile = root / "config/glib-2.0/settings/keyfile"
        keyfile.parent.mkdir(parents=True)
        scheme = "prefer-dark" if dark else "prefer-light"
        keyfile.write_text(f"[org/gnome/desktop/interface]\naccent-color='{accent}'\n"
                           f"color-scheme='{scheme}'\n{gtk_setting}font-name={font}\n"
                           f"enable-animations={animations}\n[org/gnome/desktop/a11y/interface]\n"
                           f"high-contrast={str(contrast).lower()}\n")
        env = os.environ.copy()
        for key in ("GTK_MODULES", "QML2_IMPORT_PATH", "QT_QUICK_CONTROLS_CONF", "GTK_THEME"):
            env.pop(key, None)
        env.update(
            XDG_CONFIG_HOME=str(root / "config"),
            XDG_DATA_HOME=str(root / "data"), GSETTINGS_BACKEND="keyfile",
            XDG_DATA_DIRS=f"{bundle}:" + (env.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"),
        )
        if provider == "gtk":
            if contrast:
                system = "HighContrastInverse" if dark else "HighContrast"
                env["GTK_THEME"] = system if framework == "gtk3" else "Default"
            else:
                env["GTK_THEME"] = name
        elif provider == "qt":
            env.update(QT_QPA_PLATFORMTHEME="generic", QT_STYLE_OVERRIDE=QT_STYLE,
                       THEMEBRIDGE_PREVIEW_FONT="1",
                       QT_QUICK_CONTROLS_STYLE=QT_STYLE,
                       QT_PLUGIN_PATH=str(bundle / "qt" / ("qt5" if framework == "qt5" else "qt6")),
                       QML_IMPORT_PATH=str(bundle / "qt/qml"))
        return _Window(cmd, env, sandbox)
    except OSError as exc:
        sandbox.cleanup()
        raise RuntimeError(f"无法启动 {FRAMEWORKS[framework]} 预览：{exc}") from exc
