// SPDX-License-Identifier: GPL-3.0-or-later
#include <gio/gio.h>
#ifdef THEMEBRIDGE_PANGO
#include <pango/pango.h>
#include <QFontDatabase>
#include <QGuiApplication>
#endif
#include "theme.h"
#include <QFile>
#include <QFileInfo>
#include <QIcon>
#include <QJsonDocument>
#include <QJsonObject>
#include <QRegularExpression>
#include <QStandardPaths>
#include <cmath>

namespace {
using ThemeBridgeTokens::presets;

const ThemeBridgeTokens::Style *builtInStyle(const QString &gtkTheme)
{
    // Share the catalog's exact GTK identities. Prefixes can overlap.
    for (const auto &style : ThemeBridgeTokens::styles)
        for (const auto *name : style.themes)
            if (name && gtkTheme == QLatin1String(name))
                return &style;
    return nullptr;
}

QColor mix(const QColor &base, const QColor &tint, int percent)
{
    auto channel = [percent](int a, int b) { return (a * (100-percent) + b * percent + 50) / 100; };
    return QColor(channel(base.red(), tint.red()), channel(base.green(), tint.green()),
                  channel(base.blue(), tint.blue()));
}

// Preview and deployment both place the resolved profile beside the GTK files.
// Use only the user's exact theme directory, never an arbitrary search path.
QString loadImported(const QString &gtkTheme, ThemeBridgeTokens::Style &style, ThemeBridgeColors &c)
{
    static const QRegularExpression pattern(
        R"(\AThemeBridge-(user-[a-z0-9]+(?:-[a-z0-9]+)+?)-([a-z]+)(?:-dark)?\z)");
    const auto match = pattern.match(gtkTheme);
    if (!match.hasMatch())
        return "unknown";
    bool known = false;
    for (const auto &preset : presets)
        if (match.captured(2) == QLatin1String(preset.name))
            known = true;
    if (!known)
        return "unknown";
    const auto root = QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation);
    if (root.isEmpty())
        return "unreadable";
    QFile file(root + "/themes/" + gtkTheme + "/themebridge.json");
    const QFileInfo info(file);
    constexpr int limit = 16384;
    if (info.isSymLink())
        return "unreadable";
    if (!info.exists())
        return "missing";
    if (!info.isFile() || !file.open(QIODevice::ReadOnly))
        return "unreadable";
    const auto data = file.read(limit + 1);
    if (file.error() != QFileDevice::NoError)
        return "unreadable";
    if (data.size() > limit)
        return "invalid";
    auto obj = QJsonDocument::fromJson(data).object();
    // Version 1 profiles originally omitted the version field.
    const auto version = obj.take("version");
    if (!version.isUndefined() && version.toInt() != 1)
        return "unsupported-version";
    const auto metrics = obj.value("metrics").toObject();
    const auto tint = obj.value("mix").toObject();
    const auto palette = obj.value("palette").toObject();
    if (obj.size() != 4 || !obj.value("style").isString()
        || metrics.size() != 4 || tint.size() != 5 || palette.size() != 2)
        return "invalid";
    if (obj.value("style").toString() != match.captured(1))
        return "mismatch";
    const int radius = metrics.value("radius").toInt();
    const int card = metrics.value("cardRadius").toInt();
    const int control = metrics.value("controlHeight").toInt();
    const int bar = metrics.value("barHeight").toInt();
    if (radius < 4 || radius > card || card > 256 || control < 26 || control > bar
        || bar > 256 || radius * 2 > control)
        return "invalid";
    for (const auto *role : {"surface", "hover", "selected", "selectedHover", "selectedText"}) {
        const int n = tint.value(role).toInt(-1);
        if (n < 0 || n > 100)
            return "invalid";
    }
    static const QRegularExpression rgb(R"(\A#[0-9a-fA-F]{6}\z)");
    const bool fixed = palette.value("light").toObject().contains("accent");
    for (const auto *mode : {"light", "dark"}) {
        const auto colors = palette.value(mode).toObject();
        if (colors.size() != (fixed ? 9 : 7) || fixed != colors.contains("accent")
            || fixed != colors.contains("ink"))
            return "invalid";
        for (const auto *role : {"window", "base", "view", "text", "muted", "button", "border"})
            if (!colors.contains(role))
                return "invalid";
        for (const auto &color : colors)
            if (!rgb.match(color.toString()).hasMatch())
                return "invalid";
    }
    c.styleId = match.captured(1);
    style.radius = radius;
    style.cardRadius = card;
    style.controlHeight = control;
    style.barHeight = bar;
    style.surface = tint.value("surface").toInt();
    style.hover = tint.value("hover").toInt();
    style.selected = tint.value("selected").toInt();
    style.selectedHover = tint.value("selectedHover").toInt();
    style.selectedText = tint.value("selectedText").toInt();
    const auto colors = palette.value(c.dark ? "dark" : "light").toObject();
    c.window = colors.value("window").toString();
    c.base = colors.value("base").toString();
    c.view = colors.value("view").toString();
    c.text = colors.value("text").toString();
    c.muted = colors.value("muted").toString();
    c.button = colors.value("button").toString();
    c.border = colors.value("border").toString();
    if (colors.contains("accent")) {
        c.accent = colors.value("accent").toString();
        c.ink = colors.value("ink").toString();
    }
    return {};
}

// As in GTK, scale linear RGB equally to preserve the accent's chromaticity.
// Reserve contrast for the 10% white hover overlay and 8-bit rounding.
QColor primaryFill(const QColor &accent, bool highContrast)
{
    const auto linear = [](double n) { return n <= .04045 ? n / 12.92 : std::pow((n + .055) / 1.055, 2.4); };
    const double r = linear(accent.redF()), g = linear(accent.greenF()), b = linear(accent.blueF());
    const double y = .2126 * r + .7152 * g + .0722 * b;
    const double limit = highContrast ? .097 : .134;
    if (y <= limit)
        return accent;
    const auto channel = [scale = limit / y](double value) {
        const double n = value * scale;
        return qRound(255 * (n <= .0031308 ? n * 12.92 : 1.055 * std::pow(n, 1 / 2.4) - .055));
    };
    return QColor(channel(r), channel(g), channel(b));
}

QString readKey(GSettings *settings, const char *key)
{
    auto text = g_settings_get_string(settings, key);
    const auto result = QString::fromUtf8(text);
    g_free(text);
    return result;
}
} // namespace

ThemeBridgeColors ThemeBridgeColors::from(const QString &name, bool dark, bool highContrast, bool animate,
                          const QString &gtkTheme)
{
    auto choice = &presets[0];
    for (const auto &p : presets)
        if (name == QLatin1String(p.name))
            choice = &p;

    const auto *builtIn = builtInStyle(gtkTheme);
    auto style = builtIn ? *builtIn : ThemeBridgeTokens::styles[0];
    ThemeBridgeColors c;
    c.requestedTheme = gtkTheme;
    c.styleId = QString::fromLatin1(style.id);
    c.variant = QString::fromLatin1(choice->name) + (dark ? "-dark" : "-light");
    c.dark = dark;
    c.highContrast = highContrast;
    c.duration = animate ? 120 : 0;
    c.accent = QColor::fromRgb(choice->fill);
    c.accentText = Qt::white;
    c.ink = QColor::fromRgb(dark ? choice->dark : choice->light);
    const auto &source = highContrast ? ThemeBridgeTokens::styles[0] : style;
    const auto &colors = dark ? source.dark : source.light;
    c.window = QColor::fromRgb(colors.window);
    c.base = QColor::fromRgb(colors.base);
    c.view = QColor::fromRgb(colors.view);
    c.text = QColor::fromRgb(colors.text);
    c.muted = QColor::fromRgb(colors.muted);
    c.button = QColor::fromRgb(colors.button);
    c.border = QColor::fromRgb(colors.border);
    if (highContrast) {
        c.fallbackReason = "high-contrast";
    } else if (gtkTheme.startsWith("ThemeBridge-user-")) {
        c.fallbackReason = loadImported(gtkTheme, style, c);
    } else if (!builtIn) {
        c.fallbackReason = "unknown";
    } else if (colors.fixed) {
        c.accent = QColor::fromRgb(colors.accent);
        c.ink = QColor::fromRgb(colors.ink);
    }
    c.workspace = mix(c.window, Qt::black, 10);
    c.disabled = mix(c.window, c.text, 50);
    c.radius = style.radius;
    c.cardRadius = style.cardRadius;
    c.controlHeight = style.controlHeight;
    c.barHeight = style.barHeight;
    c.field = c.button;
    c.primary = primaryFill(c.accent, highContrast);
    const QColor shade(0, 0, 6);
    c.primaryHover = highContrast ? mix(c.primary, shade, 9) : mix(c.primary, Qt::white, 10);
    c.primaryPressed = mix(c.primary, shade, 20);
    c.accentHover = mix(c.accent, Qt::white, 10);
    c.accentPressed = mix(c.accent, shade, 20);
    c.bar = mix(c.base, c.accent, style.surface);
    c.sidebar = mix(c.window, c.accent, style.surface);
    // GTK layers the accent over the actual card, sidebar or window.
    // Text selections and data cells need opaque colors on the view instead.
    const auto overlay = [&](int percent) {
        QColor color = c.accent;
        color.setAlphaF(percent / 100.0);
        return color;
    };
    c.hover = overlay(style.hover);
    c.pressed = overlay(style.selectedHover);
    c.selectionOverlay = overlay(style.selected);
    c.selected = mix(c.view, c.accent, style.selected);
    c.sidebarSelected = mix(c.sidebar, c.accent, style.selected);
    c.selectedHover = mix(c.view, c.accent, style.selectedHover);
    c.selectedText = mix(c.text, c.ink, style.selectedText);
    c.focus = mix(c.ink, c.accent, 55);
    // Entry outlines use the translucent accent ink of Adwaita. Keep
    // keyboard rings outside text fields distinct from the control surface.
    c.fieldFocus = mix(c.field, c.ink, 50);
    c.thumb = mix(c.base, c.ink, dark ? 56 : 72);
    if (highContrast) {
        c.text = dark ? Qt::white : Qt::black;
        c.muted = c.border = c.thumb = c.focus = c.fieldFocus = c.text;
        c.selectionOverlay = c.sidebarSelected = c.selected = c.selectedHover = c.primary;
        c.selectedText = Qt::white;
        // Keep at least 3:1 between the dark primary fill and its track.
        c.track = mix(c.window, c.text, dark ? 66 : 28);
        c.trough = c.troughHover = c.troughPressed = c.track;
    } else {
        c.track = mix(c.window, c.ink, 16);
        // Translucent troughs follow the actual surface, including card backgrounds.
        c.trough = c.troughHover = c.troughPressed = c.text;
        c.trough.setAlphaF(.15);
        c.troughHover.setAlphaF(.20);
        c.troughPressed.setAlphaF(.25);
    }
    c.knob = highContrast ? QColor(Qt::white) : mix(c.view, Qt::white, 80);
    // The normal Adwaita button already contains about 10% foreground.
    c.buttonHover = mix(c.button, c.text, 6);
    c.buttonPressed = mix(c.button, c.text, 22);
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
    interfaceSettings = watch("org.gnome.desktop.interface", {"accent-color", "color-scheme", "enable-animations", "icon-theme", "font-name", "gtk-theme"});
    accessibility = watch("org.gnome.desktop.a11y.interface", {"high-contrast"});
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
    auto next = ThemeBridgeColors::from(interfaceSettings ? readKey(interfaceSettings, "accent-color") : QString(),
                    interfaceSettings && readKey(interfaceSettings, "color-scheme") == "prefer-dark",
                    accessibility && g_settings_get_boolean(accessibility, "high-contrast"),
                    !interfaceSettings || g_settings_get_boolean(interfaceSettings, "enable-animations"),
                    interfaceSettings ? readKey(interfaceSettings, "gtk-theme") : QString());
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
    if (current.variant == next.variant && current.styleId == next.styleId
        && current.requestedTheme == next.requestedTheme && current.fallbackReason == next.fallbackReason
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
