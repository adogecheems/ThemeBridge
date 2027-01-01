# SPDX-License-Identifier: GPL-3.0-or-later
"""在 GTK 3/4 的图文切换按钮组执行已解析的导航定义。调用方选择 GTK 主版本。"""
import re
import warnings

import cairo
import gi

gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GObject, Gtk, Pango, PangoCairo


GTK4 = Gtk.get_major_version() == 4
H = Gtk.Orientation.HORIZONTAL
V = Gtk.Orientation.VERTICAL
GROUPS = {
    "horizontal": (V, {"sidebar", "navigation-sidebar"}),
    "vertical": (H, {"linked"}),
}
LENGTHS = ("margin", "inset", "minWidth", "minHeight", "paddingX", "paddingY", "rowGap",
           "gap", "iconSize", "stroke", "radius", "focusInset", "focusWidth")
STATES = tuple(
    "+".join(filter(None, (selection, interaction))) or "normal"
    for selection in ("", "selected")
    for interaction in ("", "hover", "pressed", "focus", "hover+focus", "pressed+focus",
                        "disabled", "inactive", "disabled+inactive")
)


def _sheet(name, row, version):
    values = row["values"]
    if (set(row) != {"values", "states"} or set(values) != set(LENGTHS)
            or set(row["states"]) != set(STATES)):
        raise ValueError(f"{name} 导航尺寸或状态集合不符")
    for key in LENGTHS:
        size = values[key]
        minimum = int(key in ("iconSize", "minHeight", "focusWidth"))
        if type(size) is not int or not minimum <= size <= 4096:
            raise ValueError(f"{name}.{key} 的尺寸无效")
    outer = values["inset"] + values["margin"]
    stroke = values["stroke"]
    safe = max(stroke, values["focusInset"] + values["focusWidth"])
    px = max(values["paddingX"], safe)
    py = max(values["paddingY"], safe)
    width = max(0, values["minWidth"] - 2 * px)
    height = max(0, values["minHeight"] - 2 * py)
    group = ".tb-navigation-" + name
    item = group + " > button.tb-navigation-item"
    # GTK 内容区的最小请求不含边框和内距。焦点使用内阴影，不改变分配。
    reset = """
        background: transparent;
        border: none;
        box-shadow: none;
        min-width: 0;
        min-height: 0;
        margin: 0;
        padding: 0;
        outline: none;
        opacity: 1;
        text-shadow: none;
        transition: none;
        animation: none;
    """
    spacing = "border-spacing: 0;" if GTK4 else ""
    effect = "" if GTK4 else "-gtk-icon-effect: none;"
    css = f"""
    {group}, {item}, {item} > box, {item} > box > * {{ {reset} {spacing} }}
    {group} {{ padding: {outer}px; }}
    {item} {{
        min-width: {width}px;
        min-height: {height}px;
        border-radius: {values['radius']}px;
        padding: {py}px {px}px;
    }}
    {item} > box > image {{
        -gtk-icon-shadow: none;
        {effect}
    }}
    """
    for state in STATES:
        colors = row["states"][state]
        fields = {"fill", "text", "border", "focus"}
        if version == 2:
            fields.add("icon")
        if fields != set(colors):
            mismatch = ", ".join(sorted(fields ^ set(colors)))
            raise ValueError(f"{name}.{state} 的颜色字段不符 {mismatch}")
        for key in fields:
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", colors[key]):
                raise ValueError(f"{name}.{state}.{key} 的颜色无效")
        # 从外边界向内分层，焦点与普通描边重叠时焦点在上。
        rings = []
        if "focus" in state:
            inset = values["focusInset"]
            if inset:
                if stroke:
                    rings.append((min(inset, stroke), "border"))
                if inset > stroke:
                    rings.append((inset, "fill"))
            rings.append((inset + values["focusWidth"], "focus"))
        if stroke:
            rings.append((stroke, "border"))
        shadow = ", ".join(f"inset 0 0 0 {end}px {colors[field]}" for end, field in rings) or "none"
        selector = f"{item}.tb-{state.replace('+', '-')}"
        css += f"""
        {selector} {{
            background-color: {colors['fill']};
            box-shadow: {shadow};
        }}
        {selector}, {selector} > box > * {{ color: {colors['text']}; }}
        {selector} > box > image {{ color: {colors.get('icon', colors['text'])}; }}
        """
    return css


def _children(widget):
    if not GTK4:
        return widget.get_children() if isinstance(widget, Gtk.Container) else []
    children = []
    child = widget.get_first_child()
    while child:
        children.append(child)
        child = child.get_next_sibling()
    return children


def _class(widget, name, enabled=True):
    if GTK4:
        (widget.add_css_class if enabled else widget.remove_css_class)(name)
    else:
        context = widget.get_style_context()
        (context.add_class if enabled else context.remove_class)(name)


def _match(group):
    if GTK4:
        classes = group.get_css_classes()
    else:
        classes = group.get_style_context().list_classes()
    for name, (axis, roles) in GROUPS.items():
        if group.get_orientation() == axis and roles.intersection(classes):
            break
    else:
        return None
    if name == "vertical":
        # linked 也用于普通工具栏。独立的关联组不提供导航语义。
        import gtk_settings
        if not gtk_settings.has_form(group.get_parent()):
            return None
    children = _children(group)
    if not any(isinstance(child, Gtk.ToggleButton) for child in children):
        return None
    items = []
    for button in children:
        if not isinstance(button, Gtk.ToggleButton) or isinstance(button, Gtk.CheckButton):
            break
        content = button.get_child()
        if not isinstance(content, Gtk.Box) or content.get_orientation() == axis:
            break
        pair = _children(content)
        if len(pair) != 2 or not isinstance(pair[0], Gtk.Image) or not isinstance(pair[1], Gtk.Label):
            break
        items.append((button, content, *pair))
    else:
        return name, items
    version = f"{Gtk.get_major_version()}.{Gtk.get_minor_version()}"
    warnings.warn(f"GTK {version} 导航 {name} 的按钮、图像或标签结构不符，保留原生分组")
    return None


def _inside4(button, window, pos):
    ok, rect = button.compute_bounds(window)
    if not ok:
        return False
    x, y = pos
    return (rect.get_x() <= x < rect.get_x() + rect.get_width()
            and rect.get_y() <= y < rect.get_y() + rect.get_height())


def _boundary4(window, pos, gesture=None):
    # GTK 4 的圆角命中包含右边和下边。保持分配与绘制不变，按整项半开区间
    # 校准真实悬停，并在原生按钮收到越界按下或释放前由捕获手势接管该序列。
    hit = window.pick(*pos, Gtk.PickFlags.DEFAULT)
    if not hit:
        return
    button = hit.get_ancestor(Gtk.ToggleButton)
    if not getattr(button, "_tb_state", None):
        return
    inside = _inside4(button, window, pos)
    if gesture and not inside:
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
    if inside != bool(button.get_state_flags() & Gtk.StateFlags.PRELIGHT):
        if inside:
            button.set_state_flags(Gtk.StateFlags.PRELIGHT, False)
        else:
            button.unset_state_flags(Gtk.StateFlags.PRELIGHT)
    return button if inside else None


def _refresh(button, *_):
    window = button.get_root() if GTK4 else button.get_toplevel()
    if not isinstance(window, Gtk.Window):
        return
    flags = button.get_state_flags()
    parts = ["selected"] if button.get_active() else []
    disabled = not button.is_sensitive()
    inactive = bool(flags & Gtk.StateFlags.BACKDROP)
    if disabled or inactive:
        if disabled:
            parts.append("disabled")
        if inactive:
            parts.append("inactive")
    else:
        pressed = bool(flags & Gtk.StateFlags.ACTIVE)
        if GTK4 and pressed and not getattr(window, "_tb_keyboard", False):
            # 指针被手势抓取时 GTK 4 在越界之后仍置 ACTIVE 和 PRELIGHT。
            pointer = getattr(window, "_tb_pointer", None)
            hit = window.pick(*pointer, Gtk.PickFlags.DEFAULT) if pointer else button
            if (not hit or (hit != button and not hit.is_ancestor(button))
                    or pointer and not _inside4(button, window, pointer)):
                flags &= ~(Gtk.StateFlags.ACTIVE | Gtk.StateFlags.PRELIGHT)
        if flags & Gtk.StateFlags.ACTIVE:
            parts.append("pressed")
        elif flags & Gtk.StateFlags.PRELIGHT:
            parts.append("hover")
        keyboard = getattr(window, "_tb_keyboard", window.get_focus_visible())
        if flags & Gtk.StateFlags.FOCUSED and keyboard:
            parts.append("focus")
    name = "tb-" + ("-".join(parts) or "normal")
    previous = getattr(button, "_tb_state", None)
    if previous != name:
        if previous:
            _class(button, previous, False)
        _class(button, name)
        button._tb_state = name


def _input(window, keyboard):
    if getattr(window, "_tb_keyboard", None) != keyboard:
        window._tb_keyboard = keyboard
        focus = window.get_focus()
        if getattr(focus, "_tb_state", None):
            _refresh(focus)


def _events3(widget, event):
    window = widget.get_toplevel()
    if getattr(window, "_tb_navigation_events", False):
        kind = event.get_event_type()
        if kind == Gdk.EventType.KEY_PRESS:
            _input(window, True)
        elif kind in (Gdk.EventType.BUTTON_PRESS, Gdk.EventType.MOTION_NOTIFY,
                      Gdk.EventType.ENTER_NOTIFY, Gdk.EventType.TOUCH_BEGIN):
            _input(window, False)
    return True


def _events4(controller, *args):
    window = controller.get_widget()
    if isinstance(controller, Gtk.EventControllerMotion):
        if getattr(window, "_tb_pointer", None) == args:
            return
        window._tb_pointer = args
        _boundary4(window, args)
        focus = window.get_focus()
        if getattr(focus, "_tb_state", None) and focus.get_state_flags() & Gtk.StateFlags.ACTIVE:
            _refresh(focus)
    elif isinstance(controller, Gtk.GestureClick):
        window._tb_pointer = args[1:]
        controller._tb_pressed = _boundary4(window, args[1:], controller)
    _input(window, isinstance(controller, Gtk.EventControllerKey))
    return False


def _release4(controller, count, x, y):
    button = getattr(controller, "_tb_pressed", None)
    controller._tb_pressed = None
    if not button:
        return
    window = controller.get_widget()
    window._tb_pointer = (x, y)
    inside = _boundary4(window, (x, y)) == button
    # 原生按钮对上沿存在悬停和释放判定不一致。只在受管按钮按下且仍在同项时
    # 提交一次原生点击信号，捕获阶段结束序列以避免重复激活。
    controller.set_state(Gtk.EventSequenceState.CLAIMED)
    if inside and button.is_sensitive():
        button.emit("clicked")


def _watch(window):
    if not getattr(window, "_tb_navigation_events", False):
        window._tb_navigation_events = True
        if GTK4:
            for cls, signal in ((Gtk.EventControllerKey, "key-pressed"),
                                (Gtk.EventControllerMotion, "motion"),
                                (Gtk.GestureClick, "pressed")):
                controller = cls.new()
                controller.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
                controller.connect(signal, _events4)
                if cls == Gtk.GestureClick:
                    controller.set_button(Gdk.BUTTON_PRIMARY)
                    controller.connect("released", _release4)
                window.add_controller(controller)


def _round_layout(clock, label):
    context = label.get_pango_context()
    if not context.get_round_glyph_positions():
        context.set_round_glyph_positions(True)
        label.get_layout().context_changed()
        label.queue_resize()


def _round_text(label):
    # GTK 4 的宿主样式更新会重置 Pango 上下文。沿用 GTK 3 的字形位置取整，
    # 保留分数行高。只随现有帧复核，未映射时断开，不额外启动逐帧刷新。
    def mapped(widget):
        clock = widget.get_frame_clock()
        widget._tb_round = clock.connect("after-paint", _round_layout, widget)
        _round_layout(clock, widget)

    def unmapped(widget):
        widget.get_frame_clock().disconnect(widget._tb_round)

    label.connect("map", mapped)
    label.connect("unmap", unmapped)
    if label.get_mapped():
        mapped(label)


def _apply(group, contract, settings):
    if not isinstance(group, Gtk.Box) or getattr(group, "_tb_navigation", False):
        return
    result = _match(group)
    if not result:
        return
    name, items = result
    v = contract[name]["values"]
    _class(group, "tb-navigation-" + name)
    group._tb_navigation = True
    group.set_spacing(v["rowGap"])
    for button, box, image, label in items:
        _class(button, "tb-navigation-item")
        box.set_spacing(v["gap"])
        box.set_hexpand(False)
        box.set_halign(Gtk.Align.FILL)
        box.set_valign(Gtk.Align.FILL if name == "horizontal" else Gtk.Align.CENTER)
        image.set_pixel_size(v["iconSize"])
        image.set_valign(Gtk.Align.CENTER)
        image.set_halign(Gtk.Align.CENTER)
        label.set_hexpand(True)
        label.set_xalign(0 if name == "horizontal" else 0.5)
        label.set_valign(Gtk.Align.CENTER)
        if GTK4:
            if settings and settings["version"] == 2:
                _round_text(label)
            label.set_wrap(True)
            label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        else:
            # GTK 3 默认逐字取整上升和下降高度，改用与 GTK 4 相同的分数字体度量。
            context = label.get_pango_context()
            options = PangoCairo.context_get_font_options(context)
            options = options.copy() if options else cairo.FontOptions()
            options.set_hint_metrics(cairo.HINT_METRICS_OFF)
            PangoCairo.context_set_font_options(context, options)
            label.set_line_wrap(True)
            label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        if not GTK4:
            button.add_events(Gdk.EventMask.POINTER_MOTION_MASK)
        button.connect("state-flags-changed", _refresh)
        button.connect("notify::active", _refresh)
        _refresh(button)
    _watch(group.get_root() if GTK4 else group.get_toplevel())
    if settings is not None:
        import gtk_settings
        gtk_settings.apply(group, settings)


def _prepare(contract, settings):
    try:
        if (set(contract) != {"version", *GROUPS} or type(contract["version"]) is not int
                or contract["version"] not in (1, 2)):
            raise ValueError("导航输入版本不匹配")
        css = "".join(_sheet(name, contract[name], contract["version"]) for name in GROUPS)
        if settings is not None:
            import gtk_settings
            css += gtk_settings.sheet(settings)
    except (KeyError, TypeError, ValueError) as error:
        warnings.warn(f"GTK {Gtk.get_major_version()} 导航输入无效，沿用原生布局，原因 {error}")
        return False
    provider = Gtk.CssProvider()
    if GTK4 and hasattr(provider, "load_from_string"):
        provider.load_from_string(css)
    else:
        provider.load_from_data(css.encode())
    priority = Gtk.STYLE_PROVIDER_PRIORITY_USER + 1
    if GTK4:
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider, priority)
    else:
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider, priority)
        GObject.add_emission_hook(Gtk.Widget, "event", _events3)
    return True


def attach(root, contract, settings=None):
    """在 GTK 完成初始化后，为已有窗口接入一次指定的导航定义。"""
    window = root.get_root() if GTK4 else root.get_toplevel()
    if not isinstance(window, Gtk.Window):
        raise ValueError("请提供已挂到窗口的 GTK 控件树")
    if not _prepare(contract, settings):
        return False

    def visit(widget):
        _apply(widget, contract, settings)
        for child in _children(widget):
            visit(child)

    visit(root)
    return True


def install(contract, settings=None):
    """隔离宿主在创建窗口前调用，按组识别后续创建的导航。"""
    if not _prepare(contract, settings):
        return False

    def realized(widget):
        _apply(widget, contract, settings)
        return True

    GObject.type_class_ref(Gtk.Widget)
    GObject.add_emission_hook(Gtk.Widget, "realize", realized)
    return True
