# SPDX-License-Identifier: GPL-3.0-or-later
"""Family and variant selectors for the manager. All entries come from Catalog."""

from gi.repository import Adw, Gtk, Pango

from .appearance import Sample, card_radius
from .engines import INSTALLED
from .thumbnails import Thumbnails
from .core import CATALOG, STYLES


def card(title, compact, group):
    button = Gtk.ToggleButton(css_classes=["flat", "tb-choice"], hexpand=True, valign=Gtk.Align.START)
    button.update_property([Gtk.AccessibleProperty.LABEL], [title])
    if group is not None:
        button.set_group(group)
    example = Sample(compact=compact)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
    box.append(example)
    line = Gtk.Box(spacing=6, margin_start=2, margin_end=2, height_request=24, halign=Gtk.Align.START)
    line.append(Gtk.Label(label=title, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                          max_width_chars=10, lines=2, ellipsize=Pango.EllipsizeMode.END))
    line.append(Gtk.Image(icon_name="object-select-symbolic", pixel_size=13,
                          valign=Gtk.Align.CENTER, css_classes=["tb-check"]))
    box.append(line)
    button.set_child(box)
    return button, example


def grid(section, labels, *, compact, on_select):
    def toggled(button, key):
        if button.get_active():
            on_select(key)
        elif len(labels) == 1:
            # A lone toggle has no GTK group to prevent deselection.
            button.set_active(True)

    # Replacing all children of a focused FlowBox can leave its keyboard
    # cursor on a removed child. Give each new group its own cursor.
    box = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                      column_spacing=16, row_spacing=16, min_children_per_line=1,
                      max_children_per_line=3 if compact else 2, css_classes=["tb-grid"])
    cards = {}
    first = None
    for key, title in labels.items():
        button, example = card(title, compact, first)
        first = first or button
        cards[key] = button, example
        button.connect("toggled", toggled, key)
        # The button itself handles focus, keyboard activation and selection.
        box.append(Gtk.FlowBoxChild(child=button, focusable=False))
    section.add(box)
    return box, cards


class ThemeLibrary(Gtk.Box):
    def __init__(self, on_change, go_to_appearance):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=22)
        self.on_change = on_change
        self.memory = {}
        self.hero = Sample(large=True)
        self.collection = Adw.PreferencesGroup(title="主题")
        self.append(self.collection)
        self.gallery = None
        self.cards = None
        self.variants = Adw.PreferencesGroup(title="变体")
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
        names = {name: name for name in CATALOG.families}
        self.gallery, self.families = grid(self.collection, names, compact=False, on_select=self._family_changed)
        self.name = None
        self.select(style)

    def _family_changed(self, name):
        if name != self.name:
            self.select(self.memory.get(name, next(iter(CATALOG.families[name]))))

    def select(self, style):
        name = CATALOG.family_of(style)
        if name != self.name:
            self.name = name
            self.families[name][0].set_active(True)
            if self.cards is not None:
                self.variants.remove(self.cards)
            self.cards, self.buttons = grid(self.variants, CATALOG.families[name],
                                            compact=True, on_select=self._picked)
        self.buttons[style][0].set_active(True)

    def _picked(self, key):
        self.style_id = key
        self.memory[self.name] = key
        self.on_change()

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
                if "gtk" not in INSTALLED:
                    hint += " 当前显示配色示意，安装 GTK 适配器可查看控件缩略图。"
                elif not shots and not pending:
                    hint = "无法预览，请检查 GTK 4、libadwaita 和主题文件"
                button.set_tooltip_text(hint)

        for name, (button, example) in self.families.items():
            style = self.memory.get(name, next(iter(CATALOG.families[name])))
            show(style, example, button)
        for key, (button, example) in self.buttons.items():
            show(key, example, button)
        show(self.style_id, self.hero)
