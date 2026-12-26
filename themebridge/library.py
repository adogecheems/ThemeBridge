# SPDX-License-Identifier: GPL-3.0-or-later
"""Family and variant selectors for the manager. All entries come from Catalog."""

from gi.repository import Adw, Gtk, Pango

from .appearance import Sample, card_radius
from .thumbnails import Thumbnails
from .core import CATALOG, STYLES


def grid(columns):
    return Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                       column_spacing=8, row_spacing=8, min_children_per_line=1,
                       max_children_per_line=columns)


def card(title, compact, group):
    button = Gtk.ToggleButton(css_classes=["card", "tb-variant"], hexpand=True)
    button.update_property([Gtk.AccessibleProperty.LABEL], [title])
    if group is not None:
        button.set_group(group)
    example = Sample(compact=compact)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    if not compact:
        button.add_css_class("tb-theme")
    box.append(example)
    line = Gtk.Box(spacing=6, margin_start=7, margin_end=7)
    line.append(Gtk.Label(label=title, css_classes=["heading" if compact else "tb-heading"],
                          xalign=0, hexpand=True, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                          lines=2, ellipsize=Pango.EllipsizeMode.END))
    line.append(Gtk.Image(icon_name="object-select-symbolic", css_classes=["tb-check"]))
    box.append(line)
    button.set_child(box)
    return button, example


class ThemeLibrary(Gtk.Box):
    def __init__(self, on_change, go_to_appearance, on_import):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=22)
        self.on_change = on_change
        self.memory = {}
        self.hero = Sample(large=True)
        self.import_button = Gtk.Button(child=Adw.ButtonContent(
            icon_name="document-open-symbolic", label="导入主题"),
            tooltip_text="打开 ThemeBridge 主题文件（.tbtheme）")
        self.import_button.connect("clicked", lambda *_: on_import())
        self.collection = Adw.PreferencesGroup(header_suffix=self.import_button)
        self.append(self.collection)
        self.gallery = None
        self.cards = grid(3)
        self.variants = Adw.PreferencesGroup(title="变体")
        self.variants.add(self.cards)
        self.append(self.variants)
        self.next = Adw.ActionRow(title="调整外观", activatable=True)
        self.next.add_prefix(Gtk.Image(icon_name="applications-graphics-symbolic"))
        self.summary = Gtk.Label(css_classes=["dim-label"])
        self.next.add_suffix(self.summary)
        self.next.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
        self.next.connect("activated", lambda *_: go_to_appearance())
        actions = Adw.PreferencesGroup()
        actions.add(self.next)
        self.append(actions)
        self.buttons = {}
        self.rebuild(CATALOG.default)

    def rebuild(self, style):
        """Replace the gallery while keeping the draft and each family's last choice."""
        if self.gallery is not None:
            self.thumbnails.close()
            self.collection.remove(self.gallery)
            card_radius.cache_clear()
            self.memory = {name: key for name, key in self.memory.items()
                           if key in CATALOG.families.get(name, {})}
        self.thumbnails = Thumbnails(self.show_images)
        self.families = {}
        if len(CATALOG.families) == 1:
            name = CATALOG.family_of(CATALOG.default)
            self.collection.set_title(name)
            self.gallery = Sample(large=True)
            self.families[name] = (None, self.gallery)
        else:
            self.collection.set_title("主题")
            self.gallery = grid(2)
            first = None
            for name in CATALOG.families:
                button, example = card(name, False, first)
                first = first or button
                self.families[name] = (button, example)
                button.connect("toggled", self._family_changed, name)
                self.gallery.insert(button, -1)
        self.collection.add(self.gallery)
        self.name = None
        self.select(style)

    def _family_changed(self, button, name):
        if button.get_active() and name != self.name:
            self.select(self.memory.get(name, next(iter(CATALOG.families[name]))))

    def select(self, style):
        name = CATALOG.family_of(style)
        if name != self.name:
            self.name = name
            family_button, _ = self.families[name]
            if family_button is not None:
                family_button.set_active(True)
            self.cards.remove_all()
            self.cards.set_max_children_per_line(min(3, len(CATALOG.families[name])))
            self.buttons.clear()
            first = None
            for key, title in CATALOG.families[name].items():
                button, example = card(title, True, first)
                first = first or button
                self.buttons[key] = (button, example)
                button.connect("toggled", self._picked, key)
                self.cards.insert(button, -1)
        self.buttons[style][0].set_active(True)

    def _picked(self, button, key):
        if button.get_active():
            self.style_id = key
            self.memory[self.name] = key
            self.on_change()
        elif len(self.buttons) == 1:
            # A solitary toggle has no GTK radio group to keep it selected.
            button.set_active(True)

    def update_preview(self, accent, mode, dark, label):
        self.summary.set_label(f'{label}，{mode}')
        self.thumbnails.request(accent, dark, self.style_id)
        self.show_images()

    def show_images(self):
        def show(style, sample, button=None):
            shots = self.thumbnails.images.get(style)
            pending = style in self.thumbnails.pending
            texture = shots[int(sample.compact)] if shots else None
            sample.update(style, *self.thumbnails.key, texture, pending)
            if button:
                hint = STYLES[style]["description" if sample.compact else "name"]
                button.set_tooltip_text(hint if shots or pending else "无法预览，请检查 GTK 4、libadwaita 和主题文件")

        for name, (button, example) in self.families.items():
            style = self.memory.get(name, next(iter(CATALOG.families[name])))
            show(style, example, button)
        for key, (button, example) in self.buttons.items():
            show(key, example, button)
        show(self.style_id, self.hero)
