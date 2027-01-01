// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "../common/theme.h"
#include <QIcon>
#include <QPainter>
#include <QPixmapCache>
#include <QStyleOption>

// Paint small, single-ink glyphs in copies of the style options. Named
// symbolic icons can be shared by the toolbar, menu, tabs and list views.
// Never flatten multicolour artwork, file thumbnails or opaque colour chips.
namespace ThemeBridgeSymbols {
inline QColor inkFor(QRgb fill, const ThemeBridgeColors &c, QStyle::State state, bool action)
{
    const bool selected = state & (QStyle::State_On | QStyle::State_Selected);
    const auto source = QColor::fromRgb(fill);
    // Preserve the hue family of coloured state symbols. Treat a blue
    // action glyph as a normal command, not as a persistent highlight.
    if (source.hsvSaturation() > 75) {
        if (!action) return {};
        const int hue = source.hue();
        if (hue < 15 || hue >= 345) return QColor(c.dark ? "#ff888c" : "#c00023");
        if (hue < 56) return QColor(c.dark ? "#ffc057" : "#995200");
        if (hue >= 90 && hue < 159) return QColor(c.dark ? "#8de698" : "#15772e");
        if (hue >= 165 && hue <= 190) return QColor(c.dark ? "#7bdff4" : "#007184");
        if (hue >= 222 && hue <= 244) return QColor(c.dark ? "#81d0ff" : "#315cb1");
        if (hue < 200 || hue >= 222) return {};
    }
    if (selected) return c.selectedText;
    if (!c.nativeControls && (state & (QStyle::State_MouseOver | QStyle::State_Sunken))) return c.ink;
    return c.text;
}

template <typename Ink>
inline QPixmap tintSymbol(const QIcon &icon, QSize size, qreal dpr, QIcon::State on,
                          const QString &key, Ink resolve)
{
    QPixmap glyph;
    if (QPixmapCache::find(key, &glyph))
        return glyph;
    // Cache rejected artwork too. A view can repaint hundreds of cells
    // per frame, often reusing exactly the same file or action icon.
    const auto original = [&]() {
        QPixmapCache::insert(key, QPixmap());
        return QPixmap();
    };
    glyph = QPixmap(size * dpr);
    glyph.setDevicePixelRatio(dpr);
    glyph.fill(Qt::transparent);
    {
        QPainter painter(&glyph);
        icon.paint(&painter, QRect(QPoint(), size), Qt::AlignCenter, QIcon::Normal, on);
    }
    const auto image = glyph.toImage().convertToFormat(QImage::Format_ARGB32_Premultiplied);
    QRgb fill = 0;
    // Ignore edge coverage when identifying the solid fill of the glyph.
    for (int y = 0; y < image.height() && !fill; ++y) {
        const auto line = reinterpret_cast<const QRgb *>(image.constScanLine(y));
        for (int x = 0; x < image.width(); ++x)
            if (qAlpha(line[x]) == 255) { fill = line[x]; break; }
    }
    if (!fill || (qAlpha(image.pixel(0, 0)) && qAlpha(image.pixel(image.width()-1, 0))
        && qAlpha(image.pixel(0, image.height()-1)) && qAlpha(image.pixel(image.width()-1, image.height()-1))))
        return original();
    // Allow two channel values of rounding error from premultiplied alpha.
    for (int y = 0; y < image.height(); ++y) {
        const auto line = reinterpret_cast<const QRgb *>(image.constScanLine(y));
        for (int x = 0; x < image.width(); ++x) {
            const QRgb pixel = line[x];
            const int a = qAlpha(pixel);
            if (!a) continue;
            if (qAbs(qRed(pixel)*255 - qRed(fill)*a) > 2*255
                || qAbs(qGreen(pixel)*255 - qGreen(fill)*a) > 2*255
                || qAbs(qBlue(pixel)*255 - qBlue(fill)*a) > 2*255)
                return original();
        }
    }
    auto ink = resolve(fill);
    if (!ink.isValid()) return original();
    QPainter tint(&glyph);
    tint.setCompositionMode(QPainter::CompositionMode_SourceIn);
    tint.fillRect(QRect(QPoint(), size), ink);
    tint.end();
    QPixmapCache::insert(key, glyph);
    return glyph;
}

inline QPixmap symbol(const QIcon &icon, QSize size, qreal dpr, const ThemeBridgeColors &c,
                      QStyle::State state, bool primary = false, bool action = true)
{
    if (icon.isNull() || !(state & QStyle::State_Enabled)
        || size.width() > 32 || size.height() > 32)
        return {};
    if (size.isEmpty()) size = QSize(16,16);
    const auto on = state & QStyle::State_On ? QIcon::On : QIcon::Off;
    const auto flags = state & (QStyle::State_On | QStyle::State_Selected
                               | QStyle::State_MouseOver | QStyle::State_Sunken);
    const auto key = QStringLiteral("ThemeBridgeQt/symbol/%1/%2/%3x%4/%5/%6/%7/%8/%9")
        .arg(icon.cacheKey()).arg(c.variant).arg(size.width()).arg(size.height())
        .arg(dpr).arg(int(flags)).arg(c.highContrast).arg(primary).arg(action);
    if (!action && !icon.name().endsWith(QLatin1String("-symbolic"))) return {};
    return tintSymbol(icon, size, dpr, on, key, [&](QRgb fill) {
        auto ink = inkFor(fill, c, state, action);
        if (!ink.isValid()) return ink;
        if (primary || (c.highContrast && (state & (QStyle::State_On | QStyle::State_Selected))))
            return c.accentText;
        if (c.highContrast) return c.text;
        return ink;
    });
}

inline void paintNavigation(const QIcon &icon, QPainter *p, const QRect &box, const QColor &text)
{
    // 各状态的文字与单色符号用同一支笔。普通图标、多色插画仍按原样绘制。
    if (icon.name().endsWith(QLatin1String("-symbolic"))) {
        const auto dpr = p->device()->devicePixelRatioF();
        const auto key = QStringLiteral("ThemeBridgeQt/navigation/%1/%2x%3/%4/%5")
            .arg(icon.cacheKey()).arg(box.width()).arg(box.height()).arg(dpr).arg(text.rgba());
        const auto glyph = tintSymbol(icon, box.size(), dpr, QIcon::Off, key, [text](QRgb) { return text; });
        if (!glyph.isNull()) {
            p->drawPixmap(box.topLeft(), glyph);
            return;
        }
    }
    icon.paint(p, box, Qt::AlignCenter, QIcon::Normal);
}

inline void recolor(QIcon &icon, QSize size, QPainter *p, const ThemeBridgeColors &c,
                    QStyle::State state, bool primary = false, bool action = true)
{
    const auto glyph = symbol(icon, size, p->device()->devicePixelRatioF(), c, state, primary, action);
    if (glyph.isNull()) return;
    const auto on = state & QStyle::State_On ? QIcon::On : QIcon::Off;
    // Avoid a second, palette-dependent tint from the base style.
    icon = QIcon(glyph);
    icon.addPixmap(glyph, QIcon::Active, on);
    icon.addPixmap(glyph, QIcon::Selected, on);
}

// QLineEdit draws its leading action directly, so prepare the icon for use
// on both standard- and high-density displays without changing its QAction.
inline QIcon fieldIcon(const QIcon &original, const ThemeBridgeColors &c)
{
    QIcon result;
    for (int dpr : {1, 2, 3}) {
        auto pixmap = symbol(original, QSize(16, 16), dpr, c, QStyle::State_Enabled);
        if (pixmap.isNull()) return original;
        result.addPixmap(pixmap);
    }
    return result;
}

inline void adapt(QStyleOptionToolButton &b, QPainter *p, const ThemeBridgeColors &c)
{
    recolor(b.icon, b.iconSize, p, c, b.state);
}
inline void adapt(QStyleOptionButton &b, QPainter *p, const ThemeBridgeColors &c)
{
    recolor(b.icon, b.iconSize, p, c, b.state, b.features & QStyleOptionButton::DefaultButton);
}
inline void adapt(QStyleOptionViewItem &item, QPainter *p, const ThemeBridgeColors &c, bool navigation = false)
{
    recolor(item.icon, item.decorationSize, p, c, item.state, false, navigation);
}
inline void adapt(QStyleOptionMenuItem &item, QPainter *p, const ThemeBridgeColors &c)
{
    recolor(item.icon, QSize(16,16), p, c, item.state);
}
} // namespace ThemeBridgeSymbols
