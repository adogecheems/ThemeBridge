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
        self.left = self.add("linkedLeft", Gtk.RadioButton.new_with_label_from_widget(None, "左"))
        self.right = self.add("linkedRight", Gtk.RadioButton.new_with_label_from_widget(self.left, "右"))
        self.left.set_mode(False)
        self.right.set_mode(False)
        self.left.set_active(True)
        disabled = self.btn("disabled", "不可用")
        disabled.set_sensitive(False)
        readonly = self.add("readonly", Gtk.Entry(text=data["readonly"], editable=False, hexpand=True))

        self.menu = self.add("menuPopup", Gtk.Menu())
        self.submenu = self.add("submenu", Gtk.Menu())
        trigger = self.add("menuButton", Gtk.MenuButton(popup=self.menu, label="操作"))
        self.menu.connect("deactivate", lambda *_: trigger.grab_focus())
        more = self.add("submenuTrigger", Gtk.MenuItem(label="更多"))
        more.set_submenu(self.submenu)
        run = Gtk.MenuItem(label="执行")
        run.connect("activate", lambda *_: self.activate())
        self.submenu.append(run)
        self.menu.append(more)
        self.popup = self.add("popover", Gtk.Popover.new(trigger))
        self.popup.add(column(Gtk.Label(label=data["tooltip"]), button("关闭", self.popup.popdown)))
        self.popup.get_child().show_all()
        self.popup.connect("closed", lambda *_: trigger.grab_focus())
        info = self.add("infoTrigger", Gtk.MenuItem(label="查看信息"))
        info.connect("activate", lambda *_: self.popup.popup())
        self.menu.append(info)
        self.menu.show_all()
        self.tip = self.add("tooltip", Gtk.Label(label=data["tooltip"]))
        trigger.set_has_tooltip(True)
        trigger.connect("query-tooltip", self.tooltip)

        start = date.fromisoformat(data["date"])
        self.calendar = self.add("calendar", Gtk.Calendar(halign=Gtk.Align.START))
        self.calendar.select_month(start.month - 1, start.year)
        self.calendar.select_day(start.day)
        self.color = Gdk.RGBA()
        self.color.parse(data["color"])
        self.font = data["font"]
        self.color_button = self.btn("colorButton", data["color"], lambda: self.choose("color"))
        self.font_button = self.btn("fontButton", self.font, lambda: self.choose("font"))

        self.run = self.btn("load", "加载", self.load)
        self.spinner = self.add("spinner", Gtk.Spinner(no_show_all=True))
        self.empty = self.add("empty", Gtk.Label(label=data["empty"]))
        self.failure = self.add("failure", Gtk.Label(label=self.data["errors"]["failed"], no_show_all=True))
        self.failure.get_style_context().add_class("error")
        self.notice = self.add("notification", Gtk.Label(label=data["notice"], no_show_all=True))
        self.notice.get_style_context().add_class("success")
        self.root = scroll(column(
            box(self.action, box(self.left, self.right, style="linked"), disabled, readonly, style="toolbar"),
            box(trigger, self.color_button, self.font_button, style="toolbar"),
            self.calendar, box(self.run, self.spinner, self.empty, self.failure, style="toolbar"), self.notice))

    def tooltip(self, widget, x, y, keyboard, tooltip):
        self.tip.show()
        tooltip.set_custom(self.tip)
        return True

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
        year, month, day = self.calendar.get_date()
        return dict(activations=self.activations, readonlyText=self.widgets["readonly"].get_text(),
                    loading=self.spinner.props.active,
                    error="failed" if self.failure.get_visible() else "",
                    date=f"{year:04d}-{month+1:02d}-{day:02d}", color=self.color.to_string(), font=self.font,
                    alignment="left" if self.left.get_active() else "right")
