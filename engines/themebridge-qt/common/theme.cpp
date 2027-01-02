// SPDX-License-Identifier: GPL-3.0-or-later
#include <gio/gio.h>
#ifdef THEMEBRIDGE_PANGO
#include <pango/pango.h>
#include <QFontDatabase>
#include <QGuiApplication>
#endif
#include "theme.h"
#include "profile.h"
#include "profile_rules.h"
#include <QJsonDocument>
#include <QIcon>
#include <QFileInfo>
#include <QStandardPaths>
#include <cmath>

namespace {
namespace Visual = ThemeBridgeVisual;
using ThemeBridgeTokens::presets;

QColor mix(const QColor &base, const QColor &tint, int percent)
{
    auto channel = [percent](int a, int b) { return (a * (100-percent) + b * percent + 50) / 100; };
    return QColor(channel(base.red(), tint.red()), channel(base.green(), tint.green()),
                  channel(base.blue(), tint.blue()));
}

QColor windowFill(const QColor &base, const QColor &accent, int percent)
{
    // GTK 先把混色结果量化到 16 位，再取高 8 位绘制。直接四舍五入到
    // 8 位会让半透明按钮在这层底色上再次舍入，通道误差累积到 2。
    const auto channel = [percent](int a, int b) {
        const int value = a * (100 - percent) + b * percent;
        return ((value * 257 + 50) / 100) >> 8;
    };
    return QColor(channel(base.red(), accent.red()), channel(base.green(), accent.green()),
                  channel(base.blue(), accent.blue()));
}

// Cairo 先把前景的预乘通道和透明度截到 8 位，再叠到窗口上。
// 三种状态分别从窗底取色，避免先绘制常态、再叠悬停色造成连续舍入。
QRgb nativeOverlay(const QColor &ink, int percent)
{
    const auto premultiplied = [percent](int value) { return ((value * 257 * percent + 50) / 100) >> 8; };
    return qRgba(premultiplied(ink.red()), premultiplied(ink.green()),
                 premultiplied(ink.blue()), premultiplied(255));
}

QColor nativeSurface(const QColor &window, const QColor &ink, int percent)
{
    const auto source = nativeOverlay(ink, percent);
    const int remaining = 255 - qAlpha(source);
    const auto over = [&](int background, int foreground) {
        return foreground + (background * remaining + 127) / 255;
    };
    return QColor(over(window.red(), qRed(source)), over(window.green(), qGreen(source)),
                  over(window.blue(), qBlue(source)));
}

QColor overlay(QColor color, int percent)
{
    color.setAlphaF(qBound(0, percent, 100) / 100.0);
    return color;
}

// As in GTK, scale linear RGB equally to preserve the accent's chromaticity.
// Reserve contrast for the 10% white hover overlay and 8-bit rounding.
QColor primaryFill(const QColor &accent, bool highContrast)
{
    const auto linear = [](double n) { return n <= .04045 ? n / 12.92 : std::pow((n + .055) / 1.055, 2.4); };
    const double r = linear(accent.redF()), g = linear(accent.greenF()), b = linear(accent.blueF());
    const double y = .2126 * r + .7152 * g + .0722 * b;
    const double limit = highContrast ? .097 : Visual::primaryLimit;
    if (y <= limit)
        return accent;
    const auto channel = [scale = limit / y](double value) {
        const double n = value * scale;
        return qRound(255 * (n <= .0031308 ? n * 12.92 : 1.055 * std::pow(n, 1 / 2.4) - .055));
    };
    return QColor(channel(r), channel(g), channel(b));
}

// 对已合并的逐状态颜色求值。强调色和系统高对比度变化时无需重新导入主题。
void resolveSettings(const QJsonObject &page, ThemeBridgeColors &c)
{
    const auto controls = page.value("controls").toObject();
    const auto navigation = controls.value("navigation").toObject();
    const auto patches = navigation.value("states").toObject();
    const auto metrics = page.value("metrics").toObject();
    const auto weights = page.value("mix").toObject();
    const auto mode = c.dark ? QStringLiteral("dark") : QStringLiteral("light");
    auto palette = page.value("palette").toObject().value(mode).toObject();
    if (!palette.contains("accent")) {
        palette.insert("accent", c.accent.name());
        palette.insert("ink", c.ink.name());
    }
    auto color = [&palette](const char *key) { return QColor(palette.value(key).toString()); };
    const int selected = weights.value("selected").toInt();
    const int hover = weights.value("hover").toInt();
    const int both = weights.value("selectedHover").toInt();
    const bool relaxed = page.value("drawingStyle").toString() == "relaxed";
    const QColor paper = c.dark ? Qt::black : Qt::white;
    const QColor ink = c.dark ? Qt::white : Qt::black;
    QJsonObject states;
    bool separateIcon = false;
    for (auto key : ThemeBridgeRules::navigationStates) {
        const QString state = QString::fromLatin1(key);
        const auto flags = state.split('+');
        const bool active = flags.contains("selected");
        const bool muted = flags.contains("disabled") || flags.contains("inactive");
        const bool over = flags.contains("hover"), down = flags.contains("pressed");
        QJsonObject paint;
        if (c.highContrast) {
            const auto bg = active ? ink : paper, fg = active ? paper : ink;
            paint = {{"fill", mix(bg, fg, down ? 25 : over ? 12 : 0).name()},
                     {"text", mix(fg, bg, muted ? 35 : 0).name()}, {"focus", fg.name()}, {"border", fg.name()}};
        } else {
            int weight = active ? selected : 0;
            if (over) weight = active ? both : hover;
            if (down) weight = active ? qBound(0, 2 * both - selected, 100) : (hover + selected + 1) / 2;
            const auto tint = color(relaxed && over && !active ? "text" : "accent");
            auto text = color(muted ? "muted" : "text");
            if (active && !muted) text = mix(text, color("ink"), weights.value("selectedText").toInt());
            paint = {{"fill", mix(color("window"), tint, weight).name()}, {"text", text.name()},
                     {"focus", palette.value("ink")}, {"border", palette.value("border")}};
        }
        paint.insert("icon", paint.value("text"));
        if (!c.highContrast) {
            const auto patch = patches.value(state).toObject();
            for (auto it = patch.constBegin(); it != patch.constEnd(); ++it) {
                const auto value = it.value().toString();
                paint.insert(it.key(), value.startsWith('@') ? palette.value(value.mid(1)) : it.value());
            }
        }
        separateIcon |= paint.value("icon") != paint.value("text");
        states.insert(state, paint);
    }
    if (!separateIcon) {
        for (auto it = states.begin(); it != states.end(); ++it) {
            auto paint = it.value().toObject();
            paint.remove("icon");
            it.value() = paint;
        }
    }
    c.settingsNavigation.insert("version", separateIcon ? 2 : 1);
    for (auto key : ThemeBridgeRules::orientations)
        c.settingsNavigation.insert(key, QJsonObject{{"values", navigation.value(key)}, {"states", states}});

    auto layout = QJsonDocument::fromJson(ThemeBridgeRules::settingsLayout).object();
    const int extra = metrics.value("controlHeight").toInt() - layout.value("controlHeight").toInt();
    layout.insert("actionHeight", layout.value("actionHeight").toInt() + extra);
    for (auto key : {"controlHeight", "barHeight"}) layout.insert(key, metrics.value(key));
    QJsonObject paint;
    if (c.highContrast) {
        paint = {{"window", paper.name()}, {"card", paper.name()}, {"button", paper.name()},
                 {"text", ink.name()}, {"border", ink.name()}, {"accent", ink.name()},
                 {"onAccent", paper.name()}, {"stroke", 2}};
    } else {
        const auto background = controls.value("button").toObject().value("background").toObject();
        paint = {{"window", palette.value("window")}, {"card", palette.value("base")},
                 {"button", background.contains(mode) ? background.value(mode) : palette.value("button")},
                 {"text", palette.value("text")}, {"border", palette.value("border")},
                 {"accent", primaryFill(color("accent"), false).name()}, {"onAccent", "#ffffff"}, {"stroke", 1}};
    }
    for (auto key : {"radius", "cardRadius"}) paint.insert(key, metrics.value(key));
    layout.insert("paint", paint);
    c.settingsLayout = layout;
}

QString readKey(GSettings *settings, const char *key)
{
    auto text = g_settings_get_string(settings, key);
    const auto result = QString::fromUtf8(text);
    g_free(text);
    return result;
}

void resolveDrawing(ThemeBridgeColors &c)
{
    // 模板回退保留用户色板和尺寸，与整份配置加载失败分开报告。
    c.drawingStyle = c.requestedDrawingStyle.isEmpty() ? QStringLiteral("standard") : c.requestedDrawingStyle;
    bool supported = false;
    for (auto id : ThemeBridgeTokens::drawingStyles)
        if (c.drawingStyle == QLatin1String(id))
            supported = true;
    if (!supported) {
        c.drawingStyle = QString::fromLatin1(ThemeBridgeTokens::defaultDrawing);
        c.drawingFallbackReason = "unknown-drawing-style";
    }
    c.tinted = !c.highContrast && c.drawingStyle == "tinted";
    c.layered = c.tinted || (!c.highContrast && c.drawingStyle == "relaxed");
    c.nativeControls = c.tinted || c.drawingStyle == "native" || c.drawingStyle == "relaxed";
}
} // namespace

ThemeBridgeColors ThemeBridgeColors::from(const QString &name, bool dark, bool highContrast, bool animate)
{
    auto choice = &presets[0];
    for (const auto &p : presets)
        if (name == QLatin1String(p.name))
            choice = &p;

    auto style = ThemeBridgeTokens::styles[0];
    ThemeBridgeColors c;
    c.styleId = QString::fromLatin1(style.id);
    c.requestedDrawingStyle = QString::fromLatin1(style.drawingStyle);
    c.variant = QString::fromLatin1(choice->name) + (dark ? "-dark" : "-light");
    c.dark = dark;
    c.highContrast = highContrast;
    c.duration = animate ? Visual::buttonDuration : 0;
    c.accent = QColor::fromRgb(choice->fill);
    c.accentText = Qt::white;
    c.ink = QColor::fromRgb(dark ? choice->dark : choice->light);
    const auto &colors = dark ? style.dark : style.light;
    c.window = QColor::fromRgb(colors.window);
    c.base = QColor::fromRgb(colors.base);
    c.view = QColor::fromRgb(colors.view);
    c.text = QColor::fromRgb(colors.text);
    c.muted = QColor::fromRgb(colors.muted);
    c.button = QColor::fromRgb(colors.button);
    c.border = QColor::fromRgb(colors.border);
    QJsonObject page;
    c.fallbackReason = ThemeBridgeProfile::load(style, c, page);
    if (!page.isEmpty()) resolveSettings(page, c);
    if (highContrast)
        c.fallbackReason = "high-contrast";
    resolveDrawing(c);
    c.workspace = mix(c.window, Qt::black, 10);
    c.radius = style.radius;
    c.cardRadius = style.cardRadius;
    c.controlHeight = style.controlHeight;
    c.barHeight = style.barHeight;
    // 柔和只放宽内容区。标题栏、连体按钮和紧凑表格保留标准尺寸。
    c.compactHeight = c.nativeControls ? Visual::controlHeight : style.controlHeight;
    c.compactRadius = c.nativeControls ? Visual::radius : style.radius;
    c.primary = c.nativeControls && !highContrast ? c.accent : primaryFill(c.accent, highContrast);
    const QColor shade(0, 0, 6);
    c.primaryHover = highContrast ? mix(c.primary, shade, 9) : mix(c.primary, Qt::white, 10);
    c.primaryPressed = mix(c.primary, shade, 20);
    c.accentHover = mix(c.accent, Qt::white, 10);
    c.accentPressed = mix(c.accent, shade, 20);
    // GNOME 的原生叠色以浅色模式的八成近黑或深色模式的白色为前景。
    // Qt 的不透明文字色按普通按钮底色设计，直接叠加会使悬停和按下偏暗。
    const auto &reference = Visual::nativePalette[dark];
    const bool defaultText = c.text == QColor::fromRgb(reference.text);
    const auto foreground = c.nativeControls && !highContrast && defaultText
        ? (dark ? QColor(Qt::white) : mix(c.window, shade, 80)) : c.text;
    c.card = c.nativeControls && dark && c.base == QColor::fromRgb(reference.base)
        ? QColor::fromRgb(Visual::darkCard) : c.base;
    // 浏览区、卡片和栏位独立从原始色板取色，编辑区仍使用未染色的 view。
    const auto weight = [&](const int *share) { return Visual::surfaceWeight(style.surface, share[dark]); };
    c.browse = c.view;
    if (c.layered) {
        if (c.view == QColor::fromRgb(reference.view))
            c.browse = windowFill(c.view, c.accent, weight(Visual::browseShare));
        if (c.base == QColor::fromRgb(reference.base))
            c.card = windowFill(c.card, c.accent, weight(Visual::cardShare));
    }
    c.browseAlternate = mix(c.browse, c.text, 4);
    const int barWeight = c.layered ? weight(Visual::barShare) : style.surface;
    c.header = mix(c.base, c.accent, barWeight);
    c.bar = c.nativeControls ? mix(c.window, c.accent, barWeight) : c.header;
    // 原生侧栏各自从未染色的底色出发。个人色板另设窗底时，保留其明暗关系。
    c.windowBase = c.window;
    const bool defaultWindow = c.windowBase == QColor::fromRgb(reference.window);
    const auto pane = defaultWindow ? QColor::fromRgb(Visual::sidebars[dark][0]) : c.windowBase;
    const auto secondary = defaultWindow ? QColor::fromRgb(Visual::sidebars[dark][1]) : c.windowBase;
    if (c.nativeControls) {
        const int sideWeight = c.layered ? weight(Visual::sidebarShare) : style.surface;
        c.sidebar = windowFill(pane, c.accent, sideWeight);
        c.secondarySidebar = windowFill(secondary, c.accent, sideWeight);
    } else {
        c.sidebar = c.secondarySidebar = mix(c.windowBase, c.accent, style.surface);
    }
    // 分隔线覆盖在各自侧栏的末端，使用与原生阴影相同的预乘通道。
    const auto divider = [&](const QColor &background) {
        if (highContrast) return QColor(dark ? Qt::white : Qt::black);
        if (c.border != QColor::fromRgb(reference.border)) return c.border;
        return c.nativeControls ? nativeSurface(background, shade, dark ? 36 : 7) : c.border;
    };
    c.sidebarBorder = divider(c.sidebar);
    c.secondarySidebarBorder = divider(c.secondarySidebar);
    if (c.layered && defaultWindow)
        c.window = windowFill(c.windowBase, c.accent, Visual::surfaceWeight(style.surface, Visual::windowShare));
    // 原生按钮和单行输入框在窗口上叠加前景色，保留个人色板的独立覆盖。
    const bool nativeButton = c.nativeControls && !highContrast
        && c.windowBase == QColor::fromRgb(reference.window) && c.button == QColor::fromRgb(reference.button);
    const QColor buttonInk = dark ? QColor(Qt::white) : shade;
    if (nativeButton)
        c.button = nativeSurface(c.window, buttonInk, dark ? 10 : 8);
    c.tabBar = !c.nativeControls ? c.sidebar : c.layered ? c.bar : c.window;
    c.field = c.search = c.button;
    if (!highContrast && !c.nativeControls && c.drawingStyle != "standard")
        c.search = overlay(c.text, 10);
    // 编辑区与数据单元格用不透明选区。列表按实际卡片底色叠加。
    c.hover = c.nativeControls ? overlay(foreground, Visual::hover) : overlay(c.accent, style.hover);
    c.pressed = c.nativeControls ? overlay(foreground, 16) : overlay(c.accent, style.selectedHover);
    c.selectionOverlay = overlay(c.accent, style.selected);
    c.selected = mix(c.view, c.accent, style.selected);
    c.selectedHover = mix(c.view, c.accent, style.selectedHover);
    c.selectedText = mix(c.text, c.ink, style.selectedText);
    c.focus = c.nativeControls ? overlay(c.ink, 50) : mix(c.ink, c.accent, 55);
    // Entry outlines use the translucent accent ink of Adwaita. Keep
    // keyboard rings outside text fields distinct from the control surface.
    c.fieldFocus = mix(c.field, c.ink, 50);
    c.thumb = c.nativeControls ? foreground : mix(c.base, c.ink, dark ? 56 : 72);
    if (highContrast) {
        c.text = dark ? Qt::white : Qt::black;
        c.muted = c.border = c.thumb = c.focus = c.fieldFocus = c.text;
        c.selectionOverlay = c.selected = c.selectedHover = c.primary;
        c.selectedText = Qt::white;
        // Keep at least 3:1 between the dark primary fill and its track.
        c.track = mix(c.windowBase, c.text, dark ? 66 : 28);
        c.trough = c.troughHover = c.troughPressed = c.track;
    } else {
        c.track = mix(c.windowBase, c.ink, 16);
        // Translucent troughs follow the actual surface, including card backgrounds.
        c.trough = c.troughHover = c.troughPressed = foreground;
        c.trough.setAlphaF(.15);
        c.troughHover.setAlphaF(.20);
        c.troughPressed.setAlphaF(.25);
    }
    const auto hover = overlay(c.accent, style.hover);
    const auto active = overlay(c.accent, style.selectedHover);
    const auto down = overlay(c.accent, 2 * style.selectedHover - style.selected);
    if (highContrast) {
        c.navigation = c.toggles = c.tabs = {c.hover, c.pressed, c.primary, c.primary, c.primary};
        // 原生高对比度列表按状态在卡片上叠色，保留选中行的文字角色。
        // 主操作、编辑区和表格选区仍使用与白色文字成对的不透明色。
        c.rows = {c.hover, c.pressed, overlay(c.accent, style.selected), active, down};
    } else if (c.layered) {
        const auto over = c.tinted ? hover : overlay(foreground, style.hover);
        const auto press = overlay(c.accent, Visual::pressWeight(style.hover, style.selected));
        c.rows = {over, press, c.selectionOverlay, active, down};
        c.navigation = c.toggles = c.tabs = c.rows;
        c.tabs.selected = overlay(c.accent, weight(Visual::tabShare));
    } else if (!c.nativeControls) {
        c.rows = {hover, active, c.selectionOverlay, active, active};
        c.navigation = c.toggles = c.tabs = c.rows;
    } else {
        // 原生行与导航保留各自的前景叠色，只为个人主题明确改动的状态使用强调色。
        const bool nativeHover = style.hover == Visual::hover;
        c.rows = {nativeHover ? overlay(foreground, 3) : hover, overlay(foreground, 8),
                  c.selectionOverlay, active, down};
        c.navigation = {nativeHover ? c.hover : hover, c.pressed,
                        style.selected == Visual::selected ? overlay(foreground, 10) : c.selectionOverlay,
                        style.selectedHover == Visual::selectedHover ? overlay(foreground, 13) : active,
                        overlay(foreground, 19)};
        c.toggles = {c.hover, c.pressed, overlay(foreground, 30), overlay(foreground, 35), overlay(foreground, 40)};
        c.tabs = {c.hover, c.pressed, Qt::transparent, c.hover, c.pressed};
    }
    // 树形表格的行、缩进和单元格可能重叠绘制，使用同一组不透明底色。
    c.cells = {c.hover, c.pressed, c.selected, c.selectedHover, c.selectedHover};
    if (c.layered) {
        const auto cell = [&](const QColor &state) {
            return nativeSurface(c.browse, state, qRound(100 * state.alphaF()));
        };
        c.cells = {cell(c.rows.hover), cell(c.rows.pressed), cell(c.rows.selected),
                   cell(c.rows.selectedHover), cell(c.rows.selectedPressed)};
    }
    // 原生普通列表悬停为 4%，分组卡片保留 3%。表格的普通行和隔行共用悬停底色。
    c.listHover = c.rows.hover;
    if (c.nativeControls && !c.layered && !highContrast) {
        if (style.hover == Visual::hover)
            c.listHover = overlay(foreground, 4);
        c.cells.hover = mix(c.browse, c.listHover, qRound(100 * c.listHover.alphaF()));
        // 仅减淡与反馈同色的派生条纹，保留应用指定的隔行配色。
        if (c.browseAlternate == c.cells.hover)
            c.browseAlternate = mix(c.browse, c.browseAlternate, 50);
    }
    c.sidebarSelected = mix(c.sidebar, c.navigation.selected, qRound(100 * c.navigation.selected.alphaF()));
    // 原生浅色文字在控件的实际底色上叠加近黑，深色为白色。
    // 调色板保留不透明的文字角色，个人主题显式修改的前景色优先。
    c.controlText = c.text;
    c.disabled = mix(c.window, QColor::fromRgb(colors.text), 50);
    if (c.nativeControls && !highContrast && defaultText) {
        // Cairo 预乘后的蓝通道是 4。Qt 对预乘值四舍五入，需在叠加前补偿。
        c.controlText = dark ? QColor(Qt::white) : overlay(QColor(0, 0, 5), 80);
        c.disabled = mix(c.window, dark ? c.controlText : mix(c.button, shade, 80), 50);
    }
    // 复选框使用原生 15%、20%、25% 前景叠色。浅色文字本身为八成不透明。
    const bool nativeChoice = c.nativeControls && !highContrast && c.border == QColor::fromRgb(reference.border);
    const auto mark = [&](int percent) {
        return overlay(c.controlText, qRound(percent * c.controlText.alphaF()));
    };
    c.choiceBorder = nativeChoice ? mark(15) : c.border;
    c.choiceHover = nativeChoice ? mark(20) : c.focus;
    c.choicePressed = nativeChoice ? mark(25) : c.pressed;
    c.controlSelectedText = !highContrast && !style.selectedText ? c.controlText : c.selectedText;
    // 正文从原始文档底色合成，避免侧栏染色和列表选中态改变查找命中。
    c.textSelection = highContrast ? c.primary : nativeSurface(c.view, c.accent, Visual::textSelection);
    c.retainedSelection = highContrast ? c.primary
        : nativeSurface(c.view, c.controlText, qRound(Visual::retainedSelection * c.controlText.alphaF()));
    // 浅色列表的八成近黑前景直接叠在当前行上。悬停和按下时，字色随底色变化。
    // 深色行保留白色，导航、编辑器和不透明选区使用各自的角色。
    c.rowSelectedText = highContrast ? c.text : c.controlSelectedText;
    if (highContrast && c.nativeControls && !dark)
        c.rowSelectedText = QColor::fromRgba(qUnpremultiply(nativeOverlay(shade, 80)));
    c.knob = highContrast ? QColor(Qt::white) : mix(c.view, Qt::white, 80);
    const auto &tint = c.nativeControls && !highContrast ? foreground : c.text;
    const int hoverPercent = Visual::buttonHover;
    c.buttonHover = nativeButton ? nativeSurface(c.window, buttonInk, dark ? 15 : 12)
                                 : mix(c.button, tint, hoverPercent);
    c.buttonPressed = nativeButton ? nativeSurface(c.window, buttonInk, dark ? 30 : 24)
                                   : mix(c.button, tint, Visual::buttonPress);
    // 普通按钮独用这组状态色，输入框、工具按钮和组合框继续取共享色板。
    const bool overrideButton = !highContrast && colors.buttonBackground >= 0;
    c.pushButton = overrideButton ? QColor::fromRgb(colors.buttonBackground) : c.button;
    c.pushButtonHover = overrideButton ? mix(c.pushButton, tint, hoverPercent) : c.buttonHover;
    c.pushButtonPressed = overrideButton ? mix(c.pushButton, tint, Visual::buttonPress) : c.buttonPressed;
    // 高对比度、内置主题和验证失败均未发布个人选择。
    const auto controls = c.selection.value("profile").toObject().value("controls").toObject();
    // 主题只覆盖独立按钮和开关。滚动条及进度提示继续采用系统动画偏好。
    c.buttonTransition = animate ? controls.value("button").toObject().value("transition").toInt(c.duration) : 0;
    c.switchTransition = animate ? controls.value("switch").toObject().value("transition").toInt(c.duration) : 0;
    const auto mode = dark ? QStringLiteral("dark") : QStringLiteral("light");
    for (auto effect : {"gradient", "outerShadow", "innerShadow"}) {
        const auto group = QLatin1String(effect) == QLatin1String("innerShadow") ? "entry" : "button";
        const auto layer = controls.value(group).toObject().value(effect).toObject().value(mode).toObject();
        if (layer.value("opacity").toInt() > 0)
            c.lighting.insert(effect, layer.toVariantMap());
    }
    if (c.lighting.contains("gradient"))
        c.lighting.insert("tint", tint);
    return c;
}

QPalette ThemeBridgeColors::palette() const
{
    QPalette p;
    p.setColor(QPalette::Window, window);
    p.setColor(QPalette::Base, view);
    p.setColor(QPalette::AlternateBase, mix(view, text, 4));
    p.setColor(QPalette::Button, button);
    p.setColor(QPalette::ToolTipBase, QColor("#26262a"));
    p.setColor(QPalette::ToolTipText, Qt::white);
    p.setColor(QPalette::Light, base);
    p.setColor(QPalette::Midlight, field);
    p.setColor(QPalette::Mid, border);
    // Some legacy delegates put BrightText on Dark in both schemes.
    p.setColor(QPalette::Dark, highContrast ? QColor(Qt::black) : dark ? workspace : muted);
    p.setColor(QPalette::Shadow, QColor(0, 0, 6, 80));
    p.setColor(QPalette::BrightText, Qt::white);
    p.setColor(QPalette::PlaceholderText, muted);
    p.setColor(QPalette::Highlight, highContrast ? primary : accent);
    p.setColor(QPalette::HighlightedText, accentText);
    p.setColor(QPalette::Link, ink);
    p.setColor(QPalette::LinkVisited, mix(ink, text, 24));
#if QT_VERSION >= QT_VERSION_CHECK(6, 6, 0)
    p.setColor(QPalette::Accent, accent);
#endif
    for (auto role : {QPalette::WindowText, QPalette::Text, QPalette::ButtonText}) {
        p.setColor(role, text);
        p.setColor(QPalette::Disabled, role, disabled);
    }
    p.setColor(QPalette::Disabled, QPalette::Highlight, selected);
    p.setColor(QPalette::Disabled, QPalette::HighlightedText, selectedText);
    return p;
}

ThemeBridgeTheme::ThemeBridgeTheme(QObject *parent) : QObject(parent)
{
    // Some platform plugins only search :/icons. Append the normal XDG paths
    // so that a desktop icon name actually resolves, keeping resources first.
    auto paths = QIcon::themeSearchPaths();
    if (paths.isEmpty() || (paths.size() == 1 && paths.first() == ":/icons")) {
        for (const auto &root : QStandardPaths::standardLocations(QStandardPaths::GenericDataLocation))
            paths << root + "/icons";
        QIcon::setThemeSearchPaths(paths);
    }
    auto watch = [this](const char *name, std::initializer_list<const char *> keys) -> GSettings * {
        auto source = g_settings_schema_source_get_default();
        auto schema = source ? g_settings_schema_source_lookup(source, name, TRUE) : nullptr;
        if (!schema)
            return nullptr;
        for (auto key : keys) {
            if (!g_settings_schema_has_key(schema, key)) {
                g_settings_schema_unref(schema);
                return nullptr;
            }
        }
        auto settings = g_settings_new_full(schema, nullptr, nullptr);
        g_settings_schema_unref(schema);
        auto notify = +[](GSettings *, gchar *, gpointer data) {
            auto self = static_cast<ThemeBridgeTheme *>(data);
            QMetaObject::invokeMethod(self, &ThemeBridgeTheme::refresh, Qt::QueuedConnection);
        };
        for (auto key : keys)
            g_signal_connect(settings, (QByteArray("changed::") + key).constData(), G_CALLBACK(notify), this);
        return settings;
    };
    interfaceSettings = watch("org.gnome.desktop.interface", {"accent-color", "color-scheme", "enable-animations", "icon-theme", "font-name"});
    accessibility = watch("org.gnome.desktop.a11y.interface", {"high-contrast"});
    connect(&watcher, &QFileSystemWatcher::fileChanged, this, &ThemeBridgeTheme::refresh);
    connect(&watcher, &QFileSystemWatcher::directoryChanged, this, &ThemeBridgeTheme::refresh);
    refresh();
    // The platform integration can initialize its icon fallback after the style.
    QMetaObject::invokeMethod(this, &ThemeBridgeTheme::refresh, Qt::QueuedConnection);
}

// Only fill a missing platform default. Application fonts, desktop plugins
// and explicit per-control typography retain priority.
std::optional<QFont> ThemeBridgeTheme::desktopFont() const
{
#ifdef THEMEBRIDGE_PANGO
    if (!qGuiApp || !interfaceSettings || !QGuiApplication::desktopSettingsAware()
        || qgetenv("QT_QPA_PLATFORMTHEME") != "generic"
        || !qgetenv("XDG_CURRENT_DESKTOP").split(':').contains("GNOME"))
        return {};
    auto font = QGuiApplication::font();
    // An isolated preview has an explicit GNOME font in its private settings.
    // Qt 5 can already have a different platform font when the style loads.
    if (qgetenv("THEMEBRIDGE_PREVIEW_FONT") != "1"
        && (font != QFontDatabase::systemFont(QFontDatabase::GeneralFont)
            || (font.family() != "Sans Serif" && font.family() != "DejaVu LGC Sans")))
        return {};
    // Limit this fallback to the user's own GNOME setting at startup.
    GVariant *setting = g_settings_get_user_value(interfaceSettings, "font-name");
    if (!setting) return {};
    auto description = pango_font_description_from_string(g_variant_get_string(setting, nullptr));
    g_variant_unref(setting);
    const auto family = QString::fromUtf8(pango_font_description_get_family(description));
    const auto size = pango_font_description_get_size(description) / double(PANGO_SCALE);
    const bool absolute = pango_font_description_get_size_is_absolute(description);
    const bool regular = pango_font_description_get_style(description) == PANGO_STYLE_NORMAL
        && pango_font_description_get_weight(description) == PANGO_WEIGHT_NORMAL;
    pango_font_description_free(description);
    if (family.isEmpty() || !regular || size <= 0) return {};
    font.setFamily(family);
    if (absolute) font.setPixelSize(qMax(1, qRound(size)));
    else font.setPointSizeF(size);
    return font;
#else
    return {};
#endif
}

void ThemeBridgeTheme::refresh()
{
    // 原子替换会让旧文件的监听失效。恢复后保留最近的现有目录，等待再次应用。
    const auto path = ThemeBridgeProfile::path();
    if (!path.isEmpty()) {
        QFileInfo parent(QFileInfo(path).absolutePath());
        while (!parent.isDir() && !parent.isRoot())
            parent.setFile(parent.absolutePath());
        const auto directory = parent.filePath();
        for (const auto &previous : watcher.directories())
            if (previous != directory)
                watcher.removePath(previous);
        if (!watcher.directories().contains(directory))
            watcher.addPath(directory);
        const QFileInfo file(path);
        if (file.isFile() && !file.isSymLink() && !watcher.files().contains(path))
            watcher.addPath(path);
    }
    auto next = ThemeBridgeColors::from(interfaceSettings ? readKey(interfaceSettings, "accent-color") : QString(),
                    interfaceSettings && readKey(interfaceSettings, "color-scheme") == "prefer-dark",
                    accessibility && g_settings_get_boolean(accessibility, "high-contrast"),
                    !interfaceSettings || g_settings_get_boolean(interfaceSettings, "enable-animations"));
    // The generic Qt platform theme may only supply hicolor. Keep an explicit
    // application/platform icon theme, including changes made after startup.
    if (interfaceSettings) {
        const auto icons = readKey(interfaceSettings, "icon-theme");
        const auto existing = QIcon::themeName();
        if (!icons.isEmpty() && (existing.isEmpty() || existing == "hicolor"
                                 || existing == appliedIcons || existing == icons || existing == icons + "-dark")) {
            auto target = icons;
            // Some icon sets use pre-painted SVGs for their symbolic icons.
            if (next.dark && !icons.endsWith("-dark") &&
                !QStandardPaths::locate(QStandardPaths::GenericDataLocation,
                                         "icons/" + icons + "-dark/index.theme").isEmpty())
                target += "-dark";
            if (existing != target)
                QIcon::setThemeName(target);
            appliedIcons = target;
            // Kirigami uses Breeze for symbols that the GNOME theme lacks.
            // Light Breeze artwork can disappear entirely on a dark surface.
            const auto fallback = QIcon::fallbackThemeName();
            if (next.dark && (fallback.isEmpty() || fallback == "breeze")
                && !QStandardPaths::locate(QStandardPaths::GenericDataLocation,
                                            "icons/breeze-dark/index.theme").isEmpty())
                QIcon::setFallbackThemeName("breeze-dark");
            else if (!next.dark && fallback == "breeze-dark")
                QIcon::setFallbackThemeName("breeze");
        }
    }
    if (current.selection == next.selection && current.variant == next.variant && current.styleId == next.styleId
        && current.settingsNavigation == next.settingsNavigation && current.settingsLayout == next.settingsLayout
        && current.requestedTheme == next.requestedTheme && current.fallbackReason == next.fallbackReason
        && current.validationField == next.validationField && current.pushButton == next.pushButton
        && current.requestedDrawingStyle == next.requestedDrawingStyle
        && current.duration == next.duration && current.highContrast == next.highContrast)
        return;
    current = next;
    emit changed();
}

ThemeBridgeTheme::~ThemeBridgeTheme()
{
    for (auto settings : {interfaceSettings, accessibility}) {
        if (settings) {
            g_signal_handlers_disconnect_by_data(settings, this);
            g_object_unref(settings);
        }
    }
}
