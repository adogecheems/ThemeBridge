# SPDX-License-Identifier: GPL-3.0-or-later
"""按钮状态、浮层与异步反馈均由真实控件和事件触发。"""
from datetime import date

from ui import Gdk, GLib, Gtk, Page, box, button, column, scroll


class Controls(Page):
    def __init__(self, app):
        super().__init__(app)
        data = self.data["controls"]
        self.activations = 0
        self.action = self.btn("action", "执行", self.activate)
        self.left = self.btn("linkedLeft", "左", toggle=True)
        self.right = self.btn("linkedRight", "右", toggle=True)
        self.right.set_group(self.left)
        self.left.set_active(True)
        disabled = self.btn("disabled", "不可用")
        disabled.set_sensitive(False)
        readonly = self.add("readonly", Gtk.Entry(text=data["readonly"], editable=False, hexpand=True))

        self.menu = self.add("menuPopup", Gtk.Popover())
        self.menu.add_css_class("menu")
        trigger = self.add("menuButton", Gtk.MenuButton(label="操作", popover=self.menu))
        self.submenu = self.add("submenu", Gtk.Popover(position=Gtk.PositionType.RIGHT))
        self.submenu.add_css_class("menu")
        self.submenu.set_child(button("执行", self.run_command))
        more = self.add("submenuTrigger", Gtk.MenuButton(label="更多", popover=self.submenu))
        self.menu.set_child(column(button("执行", self.run_command), Gtk.Separator(), more))
        self.popup = self.add("popover", Gtk.Popover())
        self.popup.set_child(column(Gtk.Label(label=data["tooltip"]), button("关闭", self.popup.popdown)))
        help_button = Gtk.MenuButton(icon_name="help-about-symbolic", popover=self.popup, has_tooltip=True)
        self.add("infoTrigger", help_button)
        self.tip = self.add("tooltip", Gtk.Label(label=data["tooltip"]))
        help_button.connect("query-tooltip", self.tooltip)

        start = date.fromisoformat(data["date"])
        self.calendar = self.add("calendar", Gtk.Calendar(halign=Gtk.Align.START))
        self.calendar.select_day(GLib.DateTime.new_local(start.year, start.month, start.day, 12, 0, 0))
        self.color = Gdk.RGBA()
        self.color.parse(data["color"])
        self.font = data["font"]
        self.color_button = self.btn("colorButton", data["color"], lambda: self.choose("color"))
        self.font_button = self.btn("fontButton", self.font, lambda: self.choose("font"))

        self.run = self.btn("load", "加载", self.load)
        self.spinner = self.add("spinner", Gtk.Spinner(visible=False))
        self.empty = self.add("empty", Gtk.Label(label=data["empty"]))
        self.failure = self.add("failure", Gtk.Label(label=self.data["errors"]["failed"], visible=False))
        self.failure.add_css_class("error")
        self.notice = self.add("notification", Gtk.Label(label=data["notice"], visible=False))
        self.notice.add_css_class("success")
        self.root = scroll(column(
            box(self.action, box(self.left, self.right, style="linked"), disabled, readonly, style="toolbar"),
            box(trigger, help_button, self.color_button, self.font_button, style="toolbar"),
            self.calendar, box(self.run, self.spinner, self.empty, self.failure, style="toolbar"), self.notice))

    def tooltip(self, widget, x, y, keyboard, tooltip):
        tooltip.set_custom(self.tip)
        return True

    def run_command(self):
        self.submenu.popdown()
        self.menu.popdown()
        self.activate()

    def activate(self):
        self.activations += 1
        count = self.activations
        self.notice.set_visible(True)

        def clear():
            if count == self.activations:
                self.notice.set_visible(False)
            return GLib.SOURCE_REMOVE

        GLib.timeout_add(3000, clear)

    def choose(self, kind):
        if kind == "color":
            trigger = self.color_button
            dialog = Gtk.ColorChooserDialog(title="选择颜色", transient_for=self.app.window, modal=True)
            dialog.set_rgba(self.color)
        else:
            trigger = self.font_button
            dialog = Gtk.FontChooserDialog(title="选择字体", transient_for=self.app.window, modal=True)
            dialog.set_font(self.font)

        def respond(window, result):
            if result == Gtk.ResponseType.OK:
                if kind == "color":
                    self.color = window.get_rgba()
                    trigger.set_label(self.color.to_string())
                else:
                    self.font = window.get_font()
                    trigger.set_label(self.font)
            self.app.close_dialog(trigger)

        dialog.connect("response", respond)
        self.app.open_dialog(dialog, {kind + "Dialog": dialog})

    def load(self):
        self.run.set_sensitive(False)
        self.empty.set_visible(False)
        self.failure.set_visible(False)
        self.spinner.set_visible(True)
        self.spinner.start()

        def finish():
            self.spinner.stop()
            self.spinner.set_visible(False)
            self.failure.set_visible(True)
            self.run.set_sensitive(True)
            return GLib.SOURCE_REMOVE

        GLib.timeout_add(800, finish)

    def values(self):
        return dict(activations=self.activations, readonlyText=self.widgets["readonly"].get_text(),
                    loading=self.spinner.get_spinning(),
                    error="failed" if self.failure.get_visible() else "",
                    date=self.calendar.get_date().format("%F"), color=self.color.to_string(), font=self.font,
                    alignment="left" if self.left.get_active() else "right")
