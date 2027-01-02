# SPDX-License-Identifier: GPL-3.0-or-later
"""生成专属预览设置，独立核对进程映射和窗口中的活动样式。"""
from hashlib import sha256
import os
from pathlib import Path

from .session import FRONTENDS, ROOT, WORKSPACE, fingerprint


def navigation_manifest(options, env=None):
    """固定设置页的定义摘要。启动时把同一份数据传给宿主。"""
    from ...navigation_profile import VARIABLE, encode, runtime, runtime_layout

    payload, digest = runtime(options)
    form = encode(runtime_layout(options))
    fields = dict(navigation=digest, settingsLayout=sha256(form.encode()).hexdigest())
    if env is not None:
        env.update({VARIABLE: payload, "THEMEBRIDGE_SETTINGS_LAYOUT": form})
    folder = FRONTENDS[options["framework"]]
    if folder in ("gtk3", "gtk4"):
        loader = ROOT / "engines/themebridge-gtk/navigation"
        if not (loader / "sitecustomize.py").is_file():
            raise ValueError("此构建缺少 GTK 导航加载器")
        fields["navigationLoader"] = fingerprint(loader)
        if env is not None:
            env.update(PYTHONPATH=str(loader), THEMEBRIDGE_GTK_API=folder[-1])
    return fields


def configure(options):
    from themebridge import core, gtk_adapter, gtk_state, preview, qt_adapter
    from themebridge.engines import REGISTRY

    home = Path.home()
    if (home.parent != Path("/tmp") or not home.name.startswith("tb-workspace-") or
            os.getenv("XDG_CONFIG_HOME") != str(home / "config") or
            os.getenv("XDG_DATA_HOME") != str(home / "data") or
            os.getenv("GSETTINGS_BACKEND") != "keyfile" or not (home / "session.conf").is_file()):
        raise RuntimeError("仅可从独立回放入口运行")
    framework, style, accent = (options[k] for k in ("framework", "style", "accent"))
    target = REGISTRY[framework]
    dark = options["scheme"] == "prefer-dark"
    contrast, native = options["high_contrast"], options["native"]
    if native and framework != "libadwaita":
        raise ValueError("独立原生参照只适用于 libadwaita")
    imported = {}
    if "catalogSource" in options:
        from .catalog import install
        imported = install(options, home)
    scale = str(options["scale"])
    font = "Adwaita Sans " + ("16" if options["large_text"] else "11")
    name = "Default" if native else core.theme_name(accent, dark, style)
    env = dict(os.environ, QT_SCALE_FACTOR=scale, GDK_SCALE=scale, THEMEBRIDGE_PREVIEW_FONT="1")
    if not native:
        env["XDG_DATA_DIRS"] = f"{core.BUNDLE}:/usr/share"
    if options["rtl"]:
        env["THEMEBRIDGE_WORKSPACE_RTL"] = "1"
    path = home / "config/glib-2.0/settings/keyfile"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"""[org/gnome/desktop/interface]
accent-color='{accent}'
color-scheme='{options["scheme"]}'
gtk-theme='{name}'
font-name='{font}'
enable-animations={str(options["animations"]).lower()}
[org/gnome/desktop/a11y/interface]
high-contrast={str(contrast).lower()}
""")
    if framework in ("gtk3", "gtk4", "libadwaita"):
        if imported and not contrast and framework != "libadwaita":
            core.prepare_theme(core.BUNDLE, home / "data", accent, dark, style)
        if framework != "libadwaita":
            env.update(gtk_adapter.preview_environment(core.BUNDLE, target, name, dark, contrast))
        elif not (native or contrast):
            env.update(gtk_adapter.gtk4_environment(core.BUNDLE, env))
            sheet = core.prepare_theme(core.BUNDLE, home / "data", accent, dark, style) / "gtk-4.0/accent-widgets.css"
            css = home / "config/gtk-4.0/gtk.css"
            css.parent.mkdir(parents=True)
            css.write_text(gtk_state.overlay_block(sheet))
        # 无 XSettings 的 Xvfb 不会把桌面键自动转发给 Gtk.Settings。
        version = "3" if framework == "gtk3" else "4"
        ini = home / f"config/gtk-{version}.0/settings.ini"
        ini.parent.mkdir(parents=True, exist_ok=True)
        settings = f"[Settings]\ngtk-font-name={font}\ngtk-enable-animations={str(options['animations']).lower()}\n"
        if framework != "libadwaita":
            settings += f"gtk-theme-name={env['GTK_THEME']}\n"
        ini.write_text(settings)
    else:
        preview.write_preview_selection(home / "data", style)
        env = qt_adapter.environment(core.BUNDLE, target, env)
    folder = FRONTENDS[framework]
    manifest = dict(bundle=fingerprint(core.BUNDLE), spec=fingerprint(WORKSPACE / "spec"),
                    frontend=fingerprint(WORKSPACE / folder))
    if imported:
        if {"THEMEBRIDGE_NAVIGATION", "THEMEBRIDGE_SETTINGS_LAYOUT", "PYTHONPATH"}.intersection(env):
            raise ValueError("个人主题回放不得通过额外导航参数接管控件")
        manifest.update(imported)
    if "navigation" in options:
        manifest.update(navigation_manifest(options, env))
    binary = ROOT / "build/workspace" / folder / ("host" if folder == "quick" else framework)
    if binary.is_file():
        manifest["executable"] = sha256(binary.read_bytes()).hexdigest()
    return env, manifest, dict(theme=name, font=font, renderer=env["GSK_RENDERER"] if folder.startswith("gtk")
                               else env["QT_QUICK_BACKEND"] if folder == "quick" else "raster")


def mapped_files(pid):
    entries = (Path("/proc") / str(pid) / "maps").read_text().splitlines()
    return {Path(s[5]) for line in entries if len(s := line.split(None, 5)) == 6 and s[5].startswith("/")}


def verify_load(options, theme, state, mapped):
    from themebridge.engines import GTK4_LOADER, GTK4_MODULE, QT_STYLE, REGISTRY

    key = options["framework"]
    load = state.get("load")
    if not isinstance(load, dict):
        raise ValueError("缺少活动样式证据")
    if options.get("rtl") and load.get("direction") != "rtl":
        raise ValueError("窗口未按从右向左排列")
    gtk = key in ("gtk3", "gtk4", "libadwaita")
    managed = not (options["native"] or gtk and options["high_contrast"])
    bundle = ROOT / "build/bundle"
    # 引导库注册后会卸载。仅旧版回放另行使用隔离的 Python 导航接入。
    excluded = {bundle / GTK4_LOADER}
    if "navigation" in options:
        excluded.add(bundle / GTK4_MODULE)
    required = [p.resolve() for p in REGISTRY[key].paths(bundle, theme)
                if p.suffix == ".so" and managed and p not in excluded]
    for path in required:
        if path not in mapped:
            raise ValueError(f"本次构建的插件没有加载 {path}")
    if gtk:
        adw = any(p.name.startswith("libadwaita-1.so") for p in mapped)
        if adw != (key == "libadwaita") or bool(load.get("adwVersion")) != adw:
            raise ValueError("普通 GTK 与 libadwaita 的实际加载结果不符")
        if (not str(load.get("gtkVersion", "")).startswith("3." if key == "gtk3" else "4.")
                or load.get("marker") is not managed):
            raise ValueError(f"GTK 版本或样式标志不符 {load}")
        if managed and key != "libadwaita" and load.get("theme") != theme:
            raise ValueError(f"GTK 主题与请求不符 {load}")
    else:
        hc = options["high_contrast"]
        expected = "standard" if hc else options["style"]
        reason = "high-contrast" if hc else ""
        if (str(load.get("style", "")).lower() != QT_STYLE.lower() or load.get("styleId") != expected
                or load.get("requestedTheme") != options["style"] or load.get("fallbackReason") != reason
                or load.get("highContrast", hc) is not hc
                or load.get("drawingFallbackReason") != ""):
            raise ValueError(f"Qt 样式或变体不符，或出现回退 {load}")
        if key in ("quick", "kirigami") and load.get("quickLoaded") is not True:
            raise ValueError("Quick 控件实际样式加载失败")
        if key == "kirigami" and load.get("kirigamiLoaded") is not True:
            raise ValueError("Kirigami 平台插件未接管实际控件")
    if gtk and adw:
        required.extend(sorted(p for p in mapped if p.name.startswith("libadwaita-1.so")))
    return dict(load, mapped=[str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p)
                              for p in required], managed=managed)
