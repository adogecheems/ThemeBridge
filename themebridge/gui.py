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
from .feedback import inspect_frameworks
from .integration import ConfirmationRequired, DesktopIntegration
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
.tb-heading {font-size: 1.08em; font-weight: 700;}
.tb-nav > row {min-height: 40px; padding: 0 13px;}
.tb-nav {margin: 6px 10px;}
"""


def preview_css():
    return "".join(f"""
    .tb-scene .tb-preview-{key} {{ border-radius: {round(card_radius(key) * CARD_SCALE)}px; }}
    """ for key in CATALOG.styles)


def draft_css(style, fill):
    # 原生模板使用当前配色，主按钮和导航项的交互由 libadwaita 绘制。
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
        self._review = None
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
        for index, make_page in enumerate((self._themes, self._preview, self._integration)):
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
        if self._review:
            self._review = None
        elif self.busy:
            self.toast.add_toast(Adw.Toast(title="正在更新设置，请稍后关闭"))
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
                     ("view-dual-symbolic", "控件预览"),
                     ("preferences-system-symbolic", "桌面集成"))
        panel = Adw.ToolbarView()
        self.split.set_sidebar(panel)
        brand = Gtk.Box(spacing=9)
        self.logo = picture(APP_ID, 28)
        brand.append(self.logo)
        brand.append(Gtk.Label(label="ThemeBridge", css_classes=["tb-heading"]))
        header = Adw.HeaderBar(title_widget=brand)
        # 标题已有标志，只去掉系统重复添加的窗口图标，保留按钮布局。
        def without_icon(_binding, layout):
            return ":".join(",".join(key for key in side.split(",") if key != "icon")
                            for side in layout.split(":")) if layout else layout

        self.get_settings().bind_property("gtk-decoration-layout", header, "decoration-layout",
                                          GObject.BindingFlags.SYNC_CREATE, without_icon)
        panel.add_top_bar(header)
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
        if index == 2:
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
        self.toast.add_toast(Adw.Toast(title=f"已导入“{self.library.name}”", use_markup=False))

    def _preview(self):
        page = column(12)
        heading = column(4)
        heading.append(Gtk.Label(label="阅读清单", css_classes=["heading"], xalign=0))
        self.badge = Gtk.Label(css_classes=["dim-label"], xalign=0, wrap=True,
                               wrap_mode=Pango.WrapMode.WORD_CHAR)
        heading.append(self.badge)
        page.append(heading)
        self.preview_rows = {}
        groups = {}
        for key, target in REGISTRY.items():
            if key not in FRAMEWORKS and key != "libadwaita":
                continue
            if target.provider not in groups:
                title = {"gtk": "GTK", "qt": "Qt"}.get(target.provider, target.engine)
                groups[target.provider] = Adw.PreferencesGroup(title=title)
                page.append(groups[target.provider])
            group = groups[target.provider]
            name = target.name
            if key == "libadwaita":
                row = Adw.ActionRow(title=name)
                row.add_suffix(Gtk.Label(label="当前窗口", css_classes=["dim-label"]))
                group.add(row)
                continue
            row = Adw.ActionRow(title=name, activatable=True, tooltip_text="在新窗口中预览")
            row.update_property([Gtk.AccessibleProperty.LABEL], [f"在新窗口中预览 {name}"])
            icon = picture("window-new-symbolic")
            icon.add_css_class("dim-label")
            row.add_suffix(icon)
            row.connect("activated", lambda _, k=key: self.launch(k))
            group.add(row)
            self.preview_rows[key] = row
        return page

    def _integration(self):
        page = column(22)
        status = Adw.PreferencesGroup(title="当前桌面")
        self.gnome = Adw.ActionRow(title="GNOME")
        self.active = Adw.ActionRow(title="ThemeBridge")
        status.add(self.gnome)
        status.add(self.active)
        self.takeover = Adw.ExpanderRow(title="主题配置", visible=False)
        self.config_count = Gtk.Label(css_classes=["dim-label"])
        self.takeover.add_suffix(self.config_count)
        self.recheck = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="重新检查",
                                  valign=Gtk.Align.CENTER, css_classes=["flat"])
        self.recheck.connect("clicked", lambda *_: self.update_status(recheck=True))
        self.takeover.add_suffix(self.recheck)
        self.takeover_rows = {}
        self.config_checks = {}
        for key, target in REGISTRY.items():
            row = Adw.ActionRow(title=target.name, use_markup=False)
            check = Gtk.Image(icon_name="object-select-symbolic", visible=False, css_classes=["accent"])
            check.update_property([Gtk.AccessibleProperty.LABEL], ["已配置"])
            row.add_suffix(check)
            self.config_checks[key] = check
            self.takeover_rows[key] = row
            self.takeover.add_row(row)
        status.add(self.takeover)
        page.append(status)
        group = Adw.PreferencesGroup()
        self.file_details = Adw.ExpanderRow(title="引擎文件", tooltip_text="检查所选主题的文件")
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
        self.running_apps = Adw.ActionRow(title="后台应用", activatable=True)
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
        self.loading = False
        self.refresh(current)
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
            # 只保留未应用的变体，预览配色始终取自当前桌面。
            current = self.store.desktop.current()
            self.applied = self._read_applied(current)
            self.refresh(current)
            self.update_status(recheck=recheck, current=current)
        return GLib.SOURCE_REMOVE

    def update_status(self, *, recheck=False, current=None):
        if self.busy:
            return
        if current is None:
            current = self.store.desktop.current()
            self.applied = self._read_applied(current)
        self.gnome.set_subtitle(GLib.markup_escape_text("，".join(
            (ACCENTS[current["accent-color"]]["label"], SCHEMES[current["color-scheme"]]))))
        legacy = self.store.legacy
        integrated = not legacy and self.store.integrated
        high_contrast = self.store.desktop.high_contrast
        applied = self.applied
        target = (current, high_contrast, applied.style, applied.gtk_managed) if integrated else None
        self.takeover.set_visible(integrated)
        if recheck or target != self._check_target:
            self._check_target = target
            self._theme_report = None
            if target:
                self._show_config(None)
                if not self._checking:
                    self._check_theme(target)

        problem = bool(self._theme_report and self._theme_report.problems)
        self.theme_warning.set_revealed(problem)
        if legacy:
            status = "请先迁移旧版设置"
        elif self._state_error:
            status = "无法读取桌面集成记录\n" + self._state_error
        elif applied.name:
            label = "已应用" if applied.gtk_managed or not applied.gtk_enabled else "上次应用"
            if problem:
                label = "加载异常"
            status = f"{label}　{applied.name}" if applied.style else applied.name
            if not applied.gtk_enabled:
                status += "，仅应用于 Qt"
            elif follow := applied.gtk_status(self.store.autostart.is_file(), high_contrast, only_issues=True):
                status += "\n" + follow
            if applied.multiple_entries:
                status += "\n请迁移旧版 GTK 设置"
        else:
            status = "未应用"
        if high_contrast:
            status += "\n高对比度已开启，暂不能应用主题"
        self.active.set_subtitle(GLib.markup_escape_text(status))
        self.restore_button.set_visible(integrated)
        self.apply_button.set_sensitive(bool(INSTALLED) and not high_contrast)
        self.apply_button.set_tooltip_text("请安装 GTK 或 Qt 适配器" if not INSTALLED else
                                           "高对比度已开启，暂不能应用主题" if high_contrast else None)

    def changed(self, *_args):
        if not self.loading:
            self.refresh()

    def refresh(self, current=None):
        if current is None:
            current = self.store.desktop.current()
        self.style_id = self.library.style_id
        self.accent = current["accent-color"]
        self.scheme = current["color-scheme"]
        self.dark = self.scheme == "prefer-dark"
        self.fixed = fixed_accent(self.style_id, self.dark)
        label = "固定配色" if self.fixed else ACCENTS[self.accent]["label"]
        self.library.update_preview(self.accent, SCHEMES[self.scheme], self.dark, label)
        fill = self.fixed or ACCENTS[self.accent]["fill"]
        self.css.load_from_string(CSS + preview_css() + draft_css(self.style_id, fill))
        title = CATALOG.styles[self.style_id]["name"]
        self.badge.set_label(f'{title}，{label}，{SCHEMES[self.scheme]}')
        self.dirty = self.style_id != self.applied.preview_style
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
            target = REGISTRY[key]
            absent = target.provider not in INSTALLED or (target.optional and item["status"] == "absent")
            actions = [] if outdated else item["actions"]
            hint = "、".join(ACTIONS[a] for a in actions) or "暂无可用操作"
            if absent:
                hint = "未安装可选扩展" if target.optional and target.provider in INSTALLED else "未安装适配器"
            self.framework_rows[key].set_subtitle(hint)
            if key in self.preview_rows:
                row = self.preview_rows[key]
                row.set_sensitive("preview" in actions)
                reason = "需更新引擎" if outdated else "缺少预览文件"
                row.set_subtitle("" if "preview" in actions else (hint if absent else reason))
            if absent:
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

    def _show_config(self, rows):
        if rows:
            count = sum(item["config"]["status"] == "configured" for item in rows.values())
            self.config_count.set_label(f"{count}/{len(rows)} 已配置")
        else:
            self.config_count.set_label("正在检查…" if rows is None else "检查失败，请重试")
        notes = set()
        for key, row in self.takeover_rows.items():
            item = rows.get(key) if rows else None
            note = ""
            if item:
                config, env = item["config"], item["environment"]
                if config["status"] != "configured":
                    note = config["reason"]
                    if note == "当前程序与上次部署的路径不同":
                        note = "应用位置已更改，请重新应用主题"
                elif env and env["status"] == "pending":
                    note = "请重新登录"
                elif env and env["status"] != "configured":
                    note = "设置冲突，请重新应用主题"
            notes.add(note)
            row.set_subtitle(note)
            self.config_checks[key].set_visible(bool(item) and not note)
        # 共用的处理办法只显示一次。
        common = notes.pop() if len(notes) == 1 else ""
        self.takeover.set_subtitle(common)
        if common:
            for row in self.takeover_rows.values():
                row.set_subtitle("")

    def _check_theme(self, target):
        from .diagnostics import check_theme
        self._checking = True

        def show(report, rows):
            self._checking = False
            # 同时只跑一组检查。重新应用相同主题也会产生新的设置快照。
            if self._check_target is not target:
                if self._check_target:
                    self._check_theme(self._check_target)
            else:
                self._theme_report = report
                self._show_config(rows or {})
                self.update_status()
            return GLib.SOURCE_REMOVE

        def run():
            current, contrast, _, _ = target
            try:
                state = self.store.state()
                rows = inspect_frameworks(self.store, state, current, contrast)
            except (OSError, ValueError, RuntimeError, GLib.Error):
                rows = None
            try:
                report = check_theme(current, high_contrast=False) if not contrast else None
            except (OSError, ValueError, RuntimeError, GLib.Error):
                # 检查本身失败不能说明主题加载异常。
                report = None
            GLib.idle_add(show, report, rows)

        def start():
            if self.get_application() is not None:
                Thread(target=run, daemon=True).start()
            return GLib.SOURCE_REMOVE

        if self.get_mapped():
            # 等当前帧绘制完再启动探针，避免和新主题的首次绘制争用资源。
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
        message = f"所选主题　{report.requested}"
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
        dialog = Adw.AlertDialog(heading="操作未完成", body=text, body_use_markup=False)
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
                self.error(f"{FRAMEWORKS[key]} 预览意外退出，请重试。")
            return GLib.SOURCE_REMOVE
        GLib.timeout_add(500, poll)

    def confirm(self, heading, body, label, restore, plan=None):
        dialog = Adw.AlertDialog(heading=heading, body=body, body_use_markup=False)
        dialog.add_response("cancel", "取消")
        dialog.add_response("ok", label)
        dialog.set_close_response("cancel")
        dialog.set_default_response("cancel")
        dialog.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE if restore
                                       else Adw.ResponseAppearance.SUGGESTED)
        dialog.connect("response", lambda _d, r: self.commit(restore, plan) if r == "ok" else None)
        dialog.present(self)

    def confirm_apply(self):
        if self._review:
            # 只读任务可以丢弃。旧回调不能覆盖用户后来发起的预检。
            self._review = None
            self._set_busy(False)
            self.external_change()
            return
        if self.busy:
            return
        if self.store.legacy:
            command = shlex.join([str(self.store.executable), "migrate"])
            dialog = Adw.AlertDialog(heading="请先迁移桌面集成",
                                     body="运行以下命令移除旧版程序和菜单入口，保留桌面设置。")
            dialog.set_extra_child(Gtk.Label(label=command, selectable=True, wrap=True,
                                             wrap_mode=Pango.WrapMode.WORD_CHAR))
            dialog.add_response("close", "关闭")
            dialog.present(self)
            return
        request = self._review = object()
        style = self.style_id
        self._set_busy(True)
        self.apply_button.set_sensitive(True)
        self.apply_button.set_label("取消")
        self.apply_button.set_tooltip_text("取消检查")

        def done(plan, error):
            if self._review is not request:
                return
            self._review = None
            if error is not None:
                self._commit_failed(error or "检查失败，请重试。")
            else:
                self._show_plan(plan)

        def run():
            try:
                plan = self.store.preflight(style=style)
            except Exception as exc:
                GLib.idle_add(done, None, str(exc))
            else:
                GLib.idle_add(done, plan, None)

        try:
            Thread(target=run, daemon=True).start()
        except RuntimeError as exc:
            done(None, str(exc))

    def _show_plan(self, plan, changed=False):
        self._set_busy(False)
        self.external_change()
        heading = "应用主题？" if plan.login_changed else "切换主题？"
        desc = CATALOG.styles.get(plan.style, {}).get("name", plan.style)
        if len(INSTALLED) == 1:
            desc += "（仅 GTK）" if "gtk" in INSTALLED else "（仅 Qt）"
        if plan.needs_confirmation:
            heading = "优先使用此主题？"
            keys = {key for issue in plan.issues if issue.action in ("confirm", "late")
                    for key in issue.keys}
            affected = []
            if keys.intersection({"gtk-theme", "GTK_THEME"}):
                affected.append("GTK")
            if "QT_STYLE_OVERRIDE" in keys:
                affected.append("Qt Widgets")
            if "QT_QUICK_CONTROLS_STYLE" in keys:
                affected.append("Qt Quick")
            if affected:
                desc += "\n" + "、".join(affected) + " 将优先使用此主题。"
        if changed:
            heading = "设置已更改，请重新确认"
        self.confirm(heading, desc, "优先使用" if plan.needs_confirmation else "应用", False, plan)

    def confirm_restore(self):
        if self.busy:
            return
        self.confirm("恢复首次应用前的设置？", "将移除桌面集成，保留手动更改和已导入的主题。", "恢复", True)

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
                       self.library.collection, self.library.variants, self.recheck, self.running_apps):
            widget.set_sensitive(not busy)
        if not busy:
            # 禁用按钮会清空焦点。用户已移动焦点时保持新位置。
            if self.get_focus() is None and self._previous_focus is not None:
                self._previous_focus.grab_focus()
            self._previous_focus = None

    def commit(self, restore, plan=None):
        if self.busy:
            return
        store = self.store
        # 确认绑定已展示的变体和系统设置。提交时再在部署锁内复核。
        style = plan.style if plan else self.style_id
        self._set_busy(True, restore)

        def run():
            try:
                relogin = restore or (plan.login_changed if plan else store.login_changed)
                if restore:
                    store.restore()
                else:
                    store.apply(style=style, confirmation=plan.token if plan else None)
            except ConfirmationRequired as exc:
                GLib.idle_add(self._show_plan, exc.plan, exc.changed)
                return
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
        text = "已恢复" if restore else "已应用主题"
        if not refreshed:
            text += "，请重启主题桥"
        if relogin:
            text += "，请注销后重新登录" if self.store.activation == "unavailable" else "，请重新登录"
        result = Adw.Toast(title=text)
        # 窄窗口先给重新登录和重载失败的提示留足空间。
        if refreshed and not relogin:
            result.set_button_label("重新检查")
            result.connect("button-clicked", lambda *_: self.go_to(2))
        self.toast.add_toast(result)
        if watcher_failed:
            self.toast.add_toast(Adw.Toast(title="配色同步失败，登录后自动重试"))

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
