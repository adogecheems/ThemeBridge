# SPDX-License-Identifier: GPL-3.0-or-later
"""Native manager. The draft belongs to this window until explicitly applied."""
from pathlib import Path
import shlex
from threading import Thread

import gi
gi.require_version("Adw", "1")
gi.require_version("Gtk", "4.0")
from gi.repository import Adw, Gdk, Gtk, Gio, GLib, GObject, Pango

from . import APP_ID, __version__
from .appearance import CARD_SCALE, card_radius, fixed_accent, picture
from .capabilities import NATIVE_DRAWINGS, drawing_style
from .core import (ACCENTS, SCHEMES, FRAMEWORKS, BUNDLE, ROOT, CATALOG,
                   AppliedTheme, Desktop, applied_theme, framework_report, import_theme, is_imported,
                   read_themes, reload_themes, supports_imports)
from .visual import suggested_color
from .engines import ACTIONS, INSTALLED, REGISTRY, STATUS
from .integration import DesktopIntegration
from .sync import start_watcher
from .library import ThemeLibrary


CSS = """
.tb-grid > flowboxchild { padding: 0; }
button.tb-choice, button.tb-choice:checked {
  padding: 0; border-radius: 10px; background: transparent; box-shadow: none; font-weight: 400;
}
button.tb-choice:focus-visible { outline: 2px solid currentColor; outline-offset: 2px; }
button.tb-choice:checked label { font-weight: 650; }
button.tb-choice .tb-check {
  min-width: 18px; min-height: 18px; border-radius: 50%;
  background: var(--accent-bg-color); color: var(--accent-fg-color);
}
button.tb-choice:not(:checked) .tb-check { opacity: 0; }
.tb-scene { border-radius: 10px; background: rgb(from var(--window-fg-color) r g b / 5%); }
button.tb-choice:hover .tb-scene { background: rgb(from var(--window-fg-color) r g b / 9%); }
button.tb-choice:active .tb-scene { background: rgb(from var(--window-fg-color) r g b / 13%); }
.tb-scene picture { box-shadow: 0 0 0 1px var(--border-color), 0 2px 4px rgba(0,0,0,.05); }
@media (prefers-contrast: more) {
  button.tb-choice .tb-check { background: var(--window-fg-color); color: var(--window-bg-color); }
}
.tb-hero { border-radius: 10px; }
.tb-hero picture { box-shadow: 0 2px 6px rgba(0,0,0,.18); }
.tb-heading {font-size: 1.08em; font-weight: 700;}
.tb-nav > row {min-height: 40px; padding: 0 13px;}
.tb-nav {margin: 6px 10px;}
.tb-swatches flowboxchild {padding: 5px;}
button.tb-tone {min-width: 34px; min-height: 34px; padding: 0; border-radius: 50%; box-shadow: none;}
button.tb-tone image {opacity: 0;}
button.tb-tone:checked image {opacity: 1;}
button.tb-tone:hover {filter: brightness(1.1);}
button.tb-tone:focus-visible {outline: 2px solid var(--window-fg-color); outline-offset: 2px;}
""" + "".join(f"""
button.tb-{key} {{ background: {tone['fill']}; color: #fff; }}
""" for key, tone in ACCENTS.items())


def preview_css():
    return "".join(f"""
    .tb-hero .tb-preview-{key} {{ border-radius: {card_radius(key)}px; }}
    .tb-scene .tb-preview-{key} {{ border-radius: {round(card_radius(key) * CARD_SCALE)}px; }}
    """ for key in CATALOG.styles)


def draft_css(style, fill):
    # 原生模板只预览草稿强调色，主按钮和导航项的交互由 libadwaita 绘制。
    profile = CATALOG.profiles[style]
    overrides = ""
    if drawing_style(profile) not in NATIVE_DRAWINGS:
        overrides = f"""
          window.tb-manager button.tb-choice .tb-check,
          window.tb-manager button.suggested-action:not(:disabled) {{
            background-color: {suggested_color(fill)};
          }}
          window.tb-manager button.suggested-action:not(:disabled):hover {{
            background-image: image(rgb(255 255 255 / 10%));
          }}
          window.tb-manager button.suggested-action:not(:disabled):active {{
            background-image: image(rgb(0 0 6 / 20%));
          }}
          window.tb-manager .tb-nav > row:selected {{
            background-color: color-mix(in srgb, {fill} {profile['mix']['selected']}%, transparent);
          }}
        """
    return f"""
        .tb-fixed-tone {{ background-color: {fill}; border-radius: 50%; }}
        @media (prefers-contrast: no-preference) {{
          window.tb-manager {{
            --accent-bg-color: {fill};
            --accent-fg-color: white;
          }}
          {overrides}
        }}
    """


def _loaded_user_css(rules):
    """GTK 4 没有公开获取用户样式的接口，只在 GtkSettings 初始化期间观察加载。"""
    signal = "gtk-private-changed"
    if not GObject.signal_lookup(signal, Gtk.StyleProvider):
        return None
    providers = set()

    def remember(provider):
        if isinstance(provider, Gtk.CssProvider):
            providers.add(provider)
        return True

    hook = GObject.add_emission_hook(Gtk.StyleProvider, signal, remember)
    if not hook:
        return None
    try:
        Gtk.Settings.get_default()
    finally:
        GObject.remove_emission_hook(Gtk.StyleProvider, signal, hook)
    # 按解析后的完整规则核对。无法唯一确认时保留原样，避免覆盖系统主题。
    matches = [p for p in providers if p.to_string() == rules]
    return matches[0] if len(matches) == 1 else None


def user_stylesheet(path):
    """在 libadwaita 启动前取得本进程可重新加载的 GTK 用户样式。"""
    display = Gdk.Display.get_default()
    if not display:
        return None
    css = Gtk.CssProvider()
    if path.is_file():
        css.load_from_path(str(path))
        rules = css.to_string()
        if rules:
            return _loaded_user_css(rules)

    # 首次应用时可能还没有 gtk.css。与 GTK 的用户样式使用相同的媒体偏好。
    settings = Gtk.Settings.get_default()
    for key in ("color-scheme", "contrast", "reduced-motion"):
        if css.find_property("prefers-" + key):
            settings.bind_property("gtk-interface-" + key, css, "prefers-" + key,
                                   GObject.BindingFlags.SYNC_CREATE)
    Gtk.StyleContext.add_provider_for_display(display, css, Gtk.STYLE_PROVIDER_PRIORITY_USER)
    return css


def column(spacing=0, **props):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing, **props)


def action(label, callback, **props):
    button = Gtk.Button(label=label, valign=Gtk.Align.CENTER, **props)
    button.connect("clicked", lambda *_: callback())
    return button


def pair(icon, title):
    line = Gtk.Box(spacing=12)
    line.append(picture(icon))
    line.append(Gtk.Label(label=title))
    return line


class Window(Adw.ApplicationWindow):
    def __init__(self, application):
        super().__init__(application=application, title="ThemeBridge", default_width=930,
                         default_height=730, width_request=340, height_request=420)
        self.add_css_class("tb-manager")
        self.store = application.store
        self.css = Gtk.CssProvider()
        if self.css.find_property("prefers-contrast"):
            self.get_settings().bind_property("gtk-interface-contrast", self.css, "prefers-contrast",
                                              GObject.BindingFlags.SYNC_CREATE)
        Gtk.StyleContext.add_provider_for_display(self.get_display(), self.css, 670)
        self.toast = Adw.ToastOverlay()
        self.set_content(self.toast)
        self.split = Adw.OverlaySplitView(min_sidebar_width=208, max_sidebar_width=232,
                                         sidebar_width_fraction=.25)
        self.toast.set_child(self.split)
        self.dirty = False
        self.loading = True
        self.busy = False
        self._sidebar()
        body = Adw.ToolbarView()
        self.split.set_content(body)
        self.title_bar = Gtk.Label(css_classes=["heading"], ellipsize=Pango.EllipsizeMode.END)
        header = Adw.HeaderBar(title_widget=self.title_bar)
        self.menu = Gtk.ToggleButton(icon_name="sidebar-show-symbolic", tooltip_text="显示侧栏",
                                     visible=False)
        self.split.bind_property("show-sidebar", self.menu, "active",
                                 GObject.BindingFlags.BIDIRECTIONAL | GObject.BindingFlags.SYNC_CREATE)
        header.pack_start(self.menu)
        import_content = Adw.ButtonContent(icon_name="list-add-symbolic", label="导入主题")
        self.import_button = Gtk.Button(child=import_content, tooltip_text="导入主题（.tbtheme）")
        self.import_button.update_property([Gtk.AccessibleProperty.LABEL], ["导入主题"])
        self.import_button.connect("clicked", self.choose_theme)
        header.pack_start(self.import_button)
        self.reset = Gtk.Button(icon_name="edit-undo-symbolic", tooltip_text="放弃未应用的更改")
        self.reset.connect("clicked", lambda *_: self.reload(refresh_imports=True))
        header.pack_start(self.reset)
        self.apply_button = action("应用", self.confirm_apply, css_classes=["suggested-action"])
        header.pack_end(self.apply_button)
        body.add_top_bar(header)
        self.theme_warning = Adw.Banner(title="桌面主题加载异常", button_label="查看详情")
        self.theme_warning.connect("button-clicked", self.show_theme_problem)
        body.add_top_bar(self.theme_warning)
        self._check_target = None
        self._theme_report = None
        self._checking = False
        fold = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 735px"))
        fold.add_setter(self.split, "collapsed", True)
        fold.add_setter(self.split, "show-sidebar", False)
        fold.add_setter(self.menu, "visible", True)
        fold.add_setter(import_content, "label", "")
        self.add_breakpoint(fold)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE,
                               transition_duration=140)
        body.set_content(self.stack)
        for index, make_page in enumerate((self._themes, self._appearance, self._preview, self._integration)):
            clamp = Adw.Clamp(maximum_size=610, tightening_threshold=500,
                              margin_top=18, margin_bottom=24, margin_start=19, margin_end=19)
            clamp.set_child(make_page())
            scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=clamp)
            self.stack.add_named(scroller, str(index))
        self.nav.connect("row-activated", self._navigate)
        self.go_to(0)
        self.reload()
        self.connect("close-request", self.cleanup)

    def cleanup(self, *_):
        if self.busy:
            self.toast.add_toast(Adw.Toast(title="正在更新桌面设置，请稍后关闭"))
            return True
        self._check_target = None
        self.library.thumbnails.close()
        Gtk.StyleContext.remove_provider_for_display(self.get_display(), self.css)
        return False

    def do_realize(self):
        Adw.ApplicationWindow.do_realize(self)
        # 开发版的独立 SVG 没有图标主题尺寸，GTK 不会自动提供 X11 窗口图标。
        if not Gtk.IconTheme.get_for_display(self.get_display()).get_icon_sizes(APP_ID):
            try:
                icon = Gdk.Texture.new_from_filename(str(ROOT / "assets" / f"{APP_ID}.svg"))
            except GLib.Error:
                return
            self.get_surface().set_icon_list([icon])

    def _sidebar(self):
        self.tabs = (("view-grid-symbolic", "主题库"),
                     ("applications-graphics-symbolic", "外观"),
                     ("view-dual-symbolic", "控件预览"),
                     ("preferences-system-symbolic", "桌面集成"))
        panel = Adw.ToolbarView()
        self.split.set_sidebar(panel)
        brand = Gtk.Box(spacing=9)
        self.logo = picture(APP_ID, 28)
        brand.append(self.logo)
        brand.append(Gtk.Label(label="ThemeBridge", css_classes=["tb-heading"]))
        panel.add_top_bar(Adw.HeaderBar(title_widget=brand))
        box = column()
        panel.set_content(box)
        self.nav = Gtk.ListBox(css_classes=["navigation-sidebar", "tb-nav"], vexpand=True)
        for icon, name in self.tabs:
            self.nav.append(pair(icon, name))
        box.append(self.nav)
        about = action("关于主题桥", self.about, css_classes=["flat"], margin_bottom=12,
                       margin_start=12, margin_end=12)
        about.set_child(pair("help-about-symbolic", "关于主题桥"))
        box.append(about)

    def go_to(self, index):
        row = self.nav.get_row_at_index(index)
        self.nav.select_row(row)
        self._navigate(self.nav, row)

    def _navigate(self, _nav, row):
        if row is None:
            return
        index = row.get_index()
        self.title_bar.set_label(self.tabs[index][1])
        self.import_button.set_visible(index == 0)
        if index == 3:
            self.update_files()
            self.update_status(recheck=True)
        self.stack.set_visible_child_name(str(index))
        if self.split.get_collapsed():
            self.split.set_show_sidebar(False)

    def _themes(self):
        self.library = ThemeLibrary(self.changed, lambda: self.go_to(1))
        return self.library

    def choose_theme(self, _button):
        theme = Gtk.FileFilter(name="主题文件（*.tbtheme）")
        theme.add_suffix("tbtheme")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(theme)
        dialog = Gtk.FileDialog(title="导入主题", accept_label="导入",
                                filters=filters, default_filter=theme)
        dialog.open(self, None, self.theme_chosen)

    def theme_chosen(self, dialog, result):
        try:
            path = dialog.open_finish(result).get_path()
            if not path:
                raise ValueError("请选择本地 .tbtheme 文件。")
            style = import_theme(Path(path))
        except GLib.Error as exc:
            if not any(exc.matches(Gtk.DialogError.quark(), code) for code in
                       (Gtk.DialogError.CANCELLED, Gtk.DialogError.DISMISSED)):
                self.error(exc.message)
            return
        except (OSError, RuntimeError, ValueError) as exc:
            self.error(str(exc))
            return
        self.library.rebuild(style)
        # Enter through FlowBoxChild so arrow navigation starts on the imported theme.
        button, _ = self.library.families[self.library.name]
        button.get_parent().child_focus(Gtk.DirectionType.TAB_FORWARD)
        self.toast.add_toast(Adw.Toast(title=f"已导入“{self.library.name}”，桌面外观未变", use_markup=False))

    def _appearance(self):
        page = column(22)
        self.style_label = Gtk.Label(css_classes=["heading"], wrap=True, xalign=0,
                                     wrap_mode=Pango.WrapMode.WORD_CHAR)
        hero = column(12)
        hero.append(self.style_label)
        hero.append(self.library.hero)
        page.append(hero)
        mode = Adw.PreferencesGroup(title="明暗模式")
        self.modes = Adw.ToggleGroup(homogeneous=True)
        for key, name in SCHEMES.items():
            self.modes.add(Adw.Toggle(name=key, label=name,
                                      tooltip="由 GNOME 决定明暗模式" if key == "default" else None))
        self.modes.connect("notify::active-name", self.changed)
        mode.add(self.modes)
        page.append(mode)
        self.color_label = Gtk.Label(css_classes=["dim-label"])
        group = Adw.PreferencesGroup(title="强调色", header_suffix=self.color_label)
        self.palette = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                                   max_children_per_line=9, min_children_per_line=3,
                                   css_classes=["tb-swatches"])
        self.swatches = {}
        first = None
        for key, tone in ACCENTS.items():
            button = Gtk.ToggleButton(tooltip_text=tone["label"], icon_name="object-select-symbolic",
                                      css_classes=["tb-tone", "tb-" + key], halign=Gtk.Align.CENTER)
            button.update_property([Gtk.AccessibleProperty.LABEL], [tone["label"]])
            if first is None:
                first = button
            else:
                button.set_group(first)
            button.connect("toggled", self.changed)
            self.swatches[key] = button
            self.palette.append(Gtk.FlowBoxChild(child=button, focusable=False))
        group.add(self.palette)
        self.fixed_row = Adw.ActionRow(title="固定配色", subtitle="保留 GNOME 的强调色")
        self.fixed_row.add_prefix(Gtk.Box(css_classes=["tb-fixed-tone"], width_request=28,
                                          height_request=28, valign=Gtk.Align.CENTER))
        # 切换整个卡片，避免隐藏唯一一行后空列表仍然投下阴影。
        self.fixed_card = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        self.fixed_card.append(self.fixed_row)
        group.add(self.fixed_card)
        page.append(group)
        following = Adw.PreferencesGroup()
        self.auto = Adw.SwitchRow(title="自动同步 GTK 主题", tooltip_text="跟随 GNOME 的强调色和明暗模式")
        self.auto.set_visible("gtk" in INSTALLED)
        self.auto.connect("notify::active", self.changed)
        following.add(self.auto)
        page.append(following)
        return page

    def _preview(self):
        page = column(12)
        heading = column(4)
        heading.append(Gtk.Label(label="阅读清单", css_classes=["heading"], xalign=0))
        self.badge = Gtk.Label(css_classes=["dim-label"], xalign=0, wrap=True,
                               wrap_mode=Pango.WrapMode.WORD_CHAR)
        heading.append(self.badge)
        page.append(heading)
        group = Adw.PreferencesGroup()
        self.preview_rows = {}
        for key, name in FRAMEWORKS.items():
            row = Adw.ActionRow(title=name, activatable=True, tooltip_text="在新窗口中预览")
            row.update_property([Gtk.AccessibleProperty.LABEL], [f"在新窗口中预览 {name}"])
            icon = picture("window-new-symbolic")
            icon.add_css_class("dim-label")
            row.add_suffix(icon)
            row.connect("activated", lambda _, k=key: self.launch(k))
            group.add(row)
            self.preview_rows[key] = row
        page.append(group)
        return page

    def _integration(self):
        page = column(22)
        status = Adw.PreferencesGroup(title="当前桌面")
        self.gnome = Adw.ActionRow(title="GNOME")
        self.active = Adw.ActionRow(title="ThemeBridge")
        status.add(self.gnome)
        status.add(self.active)
        page.append(status)
        group = Adw.PreferencesGroup()
        self.file_details = Adw.ExpanderRow(title="本地引擎文件", tooltip_text="按当前预览检查文件")
        self.file_summary = Gtk.Label(css_classes=["dim-label"])
        self.file_details.add_suffix(self.file_summary)
        self.files = {}
        self.file_issues = {}
        self.framework_rows = {}
        for key, target in REGISTRY.items():
            row = Adw.ActionRow(title=target.name)
            self.framework_rows[key] = row
            self.files[key] = Gtk.Label(css_classes=["dim-label"])
            row.add_suffix(self.files[key])
            self.file_details.add_row(row)
        group.add(self.file_details)
        self.running_apps = Adw.ActionRow(title="检查常驻应用", activatable=True,
                                          subtitle="查看关窗后仍在运行的应用")
        self.running_apps.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
        self.running_apps.connect("activated", self.show_running_apps)
        group.add(self.running_apps)
        page.append(group)
        self.restore_button = action("恢复并移除桌面集成", self.confirm_restore,
                                     css_classes=["flat", "destructive-action"], halign=Gtk.Align.CENTER)
        page.append(self.restore_button)
        return page

    def show_running_apps(self, *_args):
        from .resident import RunningApps
        if not self.get_visible_dialog():
            RunningApps(self.get_application().get_dbus_connection()).present(self)

    def _sync_preference(self):
        # 迁移保留原有同步选择，只有从未配置过桌面集成时才默认开启。
        return "gtk" in INSTALLED and (self.store.autostart.is_file() or not (self.store.integrated or self.store.legacy))

    def _read_applied(self, current):
        self._state_error = None
        if self.store.legacy or not self.store.integrated:
            return AppliedTheme()
        try:
            state = self.store.state()
        except (OSError, RuntimeError, ValueError) as exc:
            self._state_error = str(exc)
            return AppliedTheme()
        applied = applied_theme(state, current)
        if state and not applied.style and self.dirty and not self.loading:
            # 其他进程新导入的主题也能显示在桌面集成页，不能重建仍在编辑的草稿。
            return applied_theme(state, current, catalog=read_themes())
        return applied

    def reload(self, *, recheck=False, refresh_imports=False):
        if self.busy:
            return
        current = self.store.desktop.current()
        self.loading = True
        self.applied = self._read_applied(current)
        rebuild = False
        if refresh_imports or (self.applied.name and not self.applied.style):
            # 重新激活时，外部导入的主题可能沿用旧标识，也可能尚未出现在主题库。
            previous = CATALOG.styles.copy(), CATALOG.profiles
            reload_themes()
            rebuild = previous != (CATALOG.styles, CATALOG.profiles)
            if rebuild:
                self.applied = self._read_applied(current)
        if rebuild:
            self.library.rebuild(self.applied.preview_style)
        else:
            self.library.select(self.applied.preview_style)
        self.swatches[current["accent-color"]].set_active(True)
        self.modes.set_active_name(current["color-scheme"])
        self.auto.set_active(self._sync_preference())
        self.loading = False
        self.refresh()
        self.update_status(recheck=recheck, current=current)

    def external_change(self, *, activated=False):
        # 部署期间可能收到多条通知。完成或回滚后再读取最终状态。
        app = self.get_application()
        if self.busy or app is None:
            return GLib.SOURCE_REMOVE
        recheck = app.refresh_user_css()
        if not self.dirty:
            self.reload(recheck=recheck, refresh_imports=activated or recheck)
        else:
            self.update_status(recheck=recheck)
        return GLib.SOURCE_REMOVE

    def update_status(self, *, recheck=False, current=None):
        if self.busy:
            return
        if current is None:
            current = self.store.desktop.current()
            self.applied = self._read_applied(current)
        self.gnome.set_subtitle(GLib.markup_escape_text("，".join(
            (ACCENTS[current["accent-color"]]["label"], SCHEMES[current["color-scheme"]], current["gtk-theme"]))))
        legacy = self.store.legacy
        integrated = not legacy and self.store.integrated
        high_contrast = self.store.desktop.high_contrast
        applied = self.applied
        target = current if applied.style and (applied.gtk_managed or not applied.gtk_enabled) and not high_contrast else None
        if recheck or target != self._check_target:
            self._check_target = target
            self._theme_report = None
            if target and not self._checking:
                self._check_theme(target)

        problem = bool(self._theme_report and self._theme_report.problems)
        self.theme_warning.set_revealed(problem)
        if legacy:
            status = "桌面集成待迁移，请用新版运行 themebridge migrate"
        elif self._state_error:
            status = "无法读取桌面集成记录\n" + self._state_error
        elif applied.name:
            label = "已应用" if applied.gtk_managed or not applied.gtk_enabled else "上次应用"
            if problem:
                label = "加载异常"
            status = f"{label}　{applied.name}" if applied.style else applied.name
            if not applied.gtk_enabled:
                status += "，仅应用于 Qt"
            elif not applied.gtk_managed:
                status += "\n当前使用其他主题，GTK 同步已暂停"
            elif not high_contrast:
                status += "，GTK 自动同步" + ("已开启" if self.store.autostart.is_file() else "已关闭")
            if applied.multiple_entries:
                status += "\n旧版 GTK 入口待迁移，请运行 themebridge migrate"
        else:
            status = "未应用"
        if high_contrast:
            status += "\n高对比度下无法应用或同步主题"
        self.active.set_subtitle(GLib.markup_escape_text(status))
        self.restore_button.set_visible(integrated)
        self.apply_button.set_sensitive(bool(INSTALLED) and not high_contrast)
        self.apply_button.set_tooltip_text("请先安装 GTK 或 Qt 适配器" if not INSTALLED else
                                           "高对比度下无法应用主题" if high_contrast else None)

    def changed(self, *_args):
        if not self.loading:
            self.refresh()

    def refresh(self):
        active = next((key for key, button in self.swatches.items() if button.get_active()), None)
        if not active:
            return
        self.accent = active
        self.style_id = self.library.style_id
        title = f"{self.library.name} {CATALOG.families[self.library.name][self.style_id]}"
        self.style_label.set_label(title)
        self.scheme = self.modes.get_active_name()
        self.dark = self.scheme == "prefer-dark"
        self.fixed = fixed_accent(self.style_id, self.dark)
        self.palette.set_visible(not self.fixed)
        self.fixed_card.set_visible(bool(self.fixed))
        self.auto.set_tooltip_text("跟随 GNOME 的明暗模式" if self.fixed else "跟随 GNOME 的强调色和明暗模式")
        label = "固定配色" if self.fixed else ACCENTS[self.accent]["label"]
        self.library.update_preview(self.accent, SCHEMES[self.scheme], self.dark, label)
        fill = self.fixed or ACCENTS[self.accent]["fill"]
        self.css.load_from_string(CSS + preview_css() + draft_css(self.style_id, fill))
        self.color_label.set_label(self.fixed or label)
        self.badge.set_label(f'{title}，{label}，{SCHEMES[self.scheme]}')
        current = self.store.desktop.current()
        self.dirty = (self.accent != current["accent-color"] or self.scheme != current["color-scheme"]
                      or self.style_id != self.applied.preview_style
                      or self.auto.get_active() != self._sync_preference())
        self.reset.set_visible(self.dirty)
        self.update_files()

    def update_files(self):
        imported = is_imported(self.style_id)
        outdated = imported and not supports_imports(BUNDLE)
        ready = "就绪" if imported else "已构建"
        report = framework_report(BUNDLE, self.accent, self.dark, self.style_id)
        issues = {}
        missing = 0
        optional = 0
        for key, item in report.items():
            actions = [] if outdated else item["actions"]
            self.framework_rows[key].set_subtitle("、".join(ACTIONS[a] for a in actions) or "暂无可用操作")
            if key in self.preview_rows:
                self.preview_rows[key].set_sensitive("preview" in actions)
            if REGISTRY[key].provider not in INSTALLED:
                optional += 1
                self.files[key].set_label("未安装")
                self.files[key].set_css_classes(["dim-label"])
                continue
            if item["status"] != "ready":
                missing += 1
                issues[key] = STATUS[item["status"]]
            elif outdated:
                issues[key] = "需更新引擎"
            self.files[key].set_label(issues.get(key, ready))
            self.files[key].set_css_classes(["error"] if key in issues else ["dim-label"])
        if missing:
            summary = f"缺少 {missing} 项"
        elif outdated:
            summary = "需更新引擎"
        else:
            summary = f"{len(report) - optional} 项就绪"
        self.file_summary.set_label(summary)
        # 仅在异常变化时展开，保留用户选择的展开状态。
        if issues and issues != self.file_issues:
            self.file_details.set_expanded(True)
        self.file_issues = issues

    def _check_theme(self, current):
        from .diagnostics import check_theme
        self._checking = True

        def show(report):
            self._checking = False
            # 同时只跑一组检查。重新应用相同主题也会产生新的设置快照。
            if self._check_target is not current:
                if self._check_target:
                    self._check_theme(self._check_target)
            else:
                self._theme_report = report
                self.update_status()
            return GLib.SOURCE_REMOVE

        def run():
            try:
                report = check_theme(current, high_contrast=False)
            except (OSError, ValueError, GLib.Error):
                # 检查本身失败不能说明主题加载异常。
                report = None
            GLib.idle_add(show, report)

        def start():
            if self.get_application() is not None:
                Thread(target=run, daemon=True).start()
            return GLib.SOURCE_REMOVE

        if self.get_mapped():
            # 等当前帧绘制完再启动四个探针，避免和新主题的首次绘制争用资源。
            def tick(*_args):
                GLib.idle_add(start)
                return GLib.SOURCE_REMOVE

            self.add_tick_callback(tick)
        else:
            start()

    def show_theme_problem(self, _banner):
        report = self._theme_report
        if not report or not report.problems:
            return
        message = (f"部分应用可能未加载“{report.requested}”。\n"
                   "请检查主题文件，必要时从备份还原。")
        dialog = Adw.AlertDialog(heading=self.theme_warning.get_title(), body=message, body_use_markup=False)
        dialog.set_extra_child(Gtk.Label(label=report.problems, xalign=0, wrap=True, selectable=True,
                                         wrap_mode=Pango.WrapMode.WORD_CHAR))
        dialog.add_response("close", "关闭")
        dialog.add_response("retry", "重新检查")
        dialog.set_close_response("close")
        dialog.connect("response", lambda _, response:
                       self.update_status(recheck=True) if response == "retry" else None)
        dialog.present(self)

    def error(self, text):
        dialog = Adw.AlertDialog(heading="操作未完成", body=text)
        dialog.add_response("close", "关闭")
        dialog.present(self)

    def launch(self, key):
        from .preview import launch
        try:
            proc = launch(BUNDLE, key, self.accent, self.dark, self.style_id)
        except (OSError, RuntimeError, ValueError) as exc:
            self.error(str(exc))
            return
        def poll():
            code = proc.poll()
            if code is None:
                return GLib.SOURCE_CONTINUE
            if code and self.get_visible():
                self.error(f"{FRAMEWORKS[key]} 预览退出（{code}），请检查对应运行库。")
            return GLib.SOURCE_REMOVE
        GLib.timeout_add(500, poll)

    def confirm(self, heading, body, label, restore):
        dialog = Adw.AlertDialog(heading=heading, body=body)
        dialog.add_response("cancel", "取消")
        dialog.add_response("ok", label)
        dialog.set_close_response("cancel")
        dialog.set_default_response("cancel")
        dialog.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE if restore
                                       else Adw.ResponseAppearance.SUGGESTED)
        dialog.connect("response", lambda _d, r: self.commit(restore) if r == "ok" else None)
        dialog.present(self)

    def confirm_apply(self):
        if self.busy:
            return
        if self.store.legacy:
            command = shlex.join([str(self.store.executable), "migrate"])
            dialog = Adw.AlertDialog(heading="请先迁移桌面集成",
                                     body="在终端运行此命令可移除旧版程序副本和菜单入口，保留桌面设置。")
            dialog.set_extra_child(Gtk.Label(label=command, selectable=True, wrap=True,
                                             wrap_mode=Pango.WrapMode.WORD_CHAR))
            dialog.add_response("close", "关闭")
            dialog.present(self)
            return
        try:
            relogin = self.store.paths_changed
        except (OSError, RuntimeError, ValueError) as exc:
            self.error(str(exc))
            return
        sync = "开启 GTK 自动同步" if self.auto.get_active() else "关闭 GTK 自动同步"
        if "gtk" not in INSTALLED:
            sync = "仅使用 Qt 适配器"
        elif "qt" not in INSTALLED:
            sync += "，仅使用 GTK 适配器"
        desc = f"{self.badge.get_label()}\n{sync}"
        if self.applied.multiple_entries:
            desc += "\n仅保留所选配色的 GTK 入口，原恢复记录不变。"
        if self.fixed:
            desc += "\n保留 GNOME 的强调色"
        if relogin:
            self.confirm("为当前用户应用主题？", f"{desc}\n\n将更新 GNOME 外观和所选主题。\n"
                         "请重新登录，让应用加载新的主题设置。", "应用", False)
        else:
            self.confirm("切换主题？", f"{desc}\n\n若应用仍显示旧外观，\n请完全退出后再打开。", "应用", False)

    def confirm_restore(self):
        if self.busy:
            return
        self.confirm("恢复首次应用前的设置？", "将移除桌面集成。\n保留手动更改和已导入的主题。\n"
                     "请重新登录，让应用加载新的主题设置。", "恢复", True)

    def _set_busy(self, busy, restore=False):
        self.busy = busy
        if busy:
            self._previous_focus = self.get_focus()
            # 丢弃旧诊断，避免切换时展示中间状态。
            self._check_target = None
            self._theme_report = None
            self.theme_warning.set_revealed(False)
            self.apply_button.set_tooltip_text("正在恢复主题" if restore else "正在应用主题")
        self.apply_button.set_label("稍候" if busy else "应用")
        for widget in (self.apply_button, self.import_button, self.reset, self.restore_button,
                       self.library.collection, self.library.variants, self.modes, self.palette, self.auto):
            widget.set_sensitive(not busy)
        if not busy:
            # 禁用按钮会清空焦点。用户已移动焦点时保持新位置。
            if self.get_focus() is None and self._previous_focus is not None:
                self._previous_focus.grab_focus()
            self._previous_focus = None

    def commit(self, restore):
        if self.busy:
            return
        store = self.store
        # 在主线程取出确认时的草稿。完整的主题包校验由 apply 在部署锁内执行一次。
        draft = (None if self.fixed else self.accent, self.scheme, self.auto.get_active(), self.style_id)
        self._set_busy(True, restore)

        def run():
            try:
                relogin = restore or store.paths_changed
                if restore:
                    store.restore()
                else:
                    store.apply(*draft)
            except Exception as exc:
                GLib.idle_add(self._commit_failed, str(exc))
                return
            watcher_failed = False
            if not restore and "gtk" in INSTALLED and store.autostart.is_file():
                try:
                    start_watcher(store)
                except OSError:
                    watcher_failed = True
            # 和设置通知同优先级，在下一次绘制前一并更新选择和用户样式。
            GLib.idle_add(self._commit_done, restore, relogin, watcher_failed,
                          priority=GLib.PRIORITY_DEFAULT)

        try:
            Thread(target=run).start()
        except RuntimeError as exc:
            self._commit_failed(str(exc))

    def _commit_failed(self, message):
        self._set_busy(False)
        self.external_change()
        self.error(message)

    def _commit_done(self, restore, relogin, watcher_failed):
        self._set_busy(False)
        refreshed = self.get_application().reload_user_css()
        self.reload(recheck=True)
        text = "已恢复" if restore else "已应用"
        if not refreshed:
            text += "，请重启主题桥"
        if relogin:
            text += "，请重新登录"
        result = Adw.Toast(title=text)
        # 窄窗口先给重新登录和重载失败的提示留足空间。
        if refreshed and not relogin:
            result.set_button_label("检查常驻应用")
            result.connect("button-clicked", self.show_running_apps)
        self.toast.add_toast(result)
        if watcher_failed:
            self.toast.add_toast(Adw.Toast(title="GTK 自动同步启动失败，重新登录时重试"))

    def about(self):
        dialog = Adw.AboutDialog(application_name="ThemeBridge", version=__version__,
            comments="在 GNOME 上统一 GTK 与 Qt 应用的外观。", developer_name="ThemeBridge",
            application_icon=APP_ID)
        dialog.present(self)


class Manager(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)
        self.store = DesktopIntegration(Desktop())

    def do_startup(self):
        self._css_version = self._deployment_version()
        self.user_css = user_stylesheet(self.store.css)
        Adw.Application.do_startup(self)
        icons = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
        icons.add_search_path(str(ROOT / "assets"))
        Gtk.Window.set_default_icon_name(APP_ID)
        self._pending_change = None
        # 其他进程最后发布选择。即使 GTK 名和用户样式没有变化也要刷新状态。
        self._monitors = []
        for path in (self.store.css, self.store.marker):
            try:
                monitor = Gio.File.new_for_path(str(path)).monitor_file(Gio.FileMonitorFlags.NONE, None)
            except GLib.Error:
                continue
            monitor.connect("changed", self._queue_change)
            self._monitors.append(monitor)
        self.store.desktop.listen(self._queue_change)

    def do_shutdown(self):
        for monitor in self._monitors:
            monitor.cancel()
        if self._pending_change is not None:
            GLib.source_remove(self._pending_change)
        Adw.Application.do_shutdown(self)

    def _queue_change(self, source, *_args):
        if self._pending_change is not None:
            return
        if source in self._monitors and self._css_version == self._deployment_version():
            return

        def notify():
            self._pending_change = None
            win = self.get_active_window()
            if win:
                win.external_change()
            return GLib.SOURCE_REMOVE

        self._pending_change = GLib.idle_add(notify)

    def _deployment_version(self):
        # 重新部署同名个人变体时，导入行不变，但它所引用的文件已经替换。
        def version(path):
            try:
                info = path.stat()
                return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns
            except OSError:
                return None
        return version(self.store.css), version(self.store.marker)

    def refresh_user_css(self):
        if self._css_version == self._deployment_version():
            return False
        if not self.reload_user_css():
            win = self.get_active_window()
            if win:
                win.toast.add_toast(Adw.Toast(title="请重启主题桥以更新外观"))
        return True

    def reload_user_css(self):
        # 主线程马上会读取最新设置，合并之前排队的通知。
        if self._pending_change is not None:
            GLib.source_remove(self._pending_change)
            self._pending_change = None
        self._css_version = self._deployment_version()
        if self.user_css is None:
            return False
        # 从原路径重新解析相对导入。恢复时若文件已移除，清空之前的整套规则。
        if self.store.css.is_file():
            self.user_css.load_from_path(str(self.store.css))
        else:
            self.user_css.load_from_string("")
        return True

    def do_activate(self):
        win = self.get_active_window()
        if win:
            win.external_change(activated=True)
        else:
            self.refresh_user_css()
            win = Window(self)
        win.present()
