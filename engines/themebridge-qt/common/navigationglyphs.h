// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QColor>
#include <QFont>
#include <QGuiApplication>
#include <QImage>
#include <QSharedPointer>
#include <QtMath>
#ifdef THEMEBRIDGE_NAVIGATION_PANGO
#include <pango/pangocairo.h>
#endif

namespace ThemeBridgeGlyphs {
// 普通行只接管继承的单行正文，保留应用明确指定的字体、文字装饰及排版。
inline bool inheritedRow(const QFont &font, const QString &text)
{
    return !text.isEmpty() && font == QGuiApplication::font() && font.styleName().isEmpty()
        && !font.italic() && !font.bold() && !text.contains(QChar::Tabulation);
}

struct Line {
    int width = 0, height = 0;
    qreal baseline = 0;
#ifdef THEMEBRIDGE_NAVIGATION_PANGO
    QSharedPointer<PangoLayout> layout = {};
#endif
};

#ifdef THEMEBRIDGE_NAVIGATION_PANGO
inline PangoWeight weight(const QFont &font)
{
#if QT_VERSION >= QT_VERSION_CHECK(6, 0, 0)
    return static_cast<PangoWeight>(font.weight());
#else
    // Qt 5 的字重使用 0 到 99，非标准中间值取最近的一级。
    int distance = 100, matched = 400, value = 100;
    for (auto level : {QFont::Thin, QFont::ExtraLight, QFont::Light, QFont::Normal, QFont::Medium,
                       QFont::DemiBold, QFont::Bold, QFont::ExtraBold, QFont::Black}) {
        const int diff = qAbs(font.weight() - int(level));
        if (diff < distance) {
            distance = diff;
            matched = value;
        }
        value += 100;
    }
    return static_cast<PangoWeight>(matched);
#endif
}

// 只处理普通单行。显式装饰、特殊字距和断行都由原有控件处理。
inline Line shape(const QFont &font, int dpi, const QString &text, bool roundPositions = true)
{
    if (text.isEmpty() || text.size() > 1024 || text.contains(QChar::LineFeed)
        || text.contains(QChar::CarriageReturn) || text.contains(QChar::ParagraphSeparator)
        || text.contains(QChar::LineSeparator) || text.contains(QChar::Null)
        // 共享排版只带一个字体系列。多系列优先级及禁用字形合并由 Qt 原生处理。
        || font.families().size() > 1 || !font.kerning() || (font.styleStrategy() & QFont::NoFontMerging)
        || font.capitalization() != QFont::MixedCase || font.underline() || font.overline()
        || font.strikeOut() || font.wordSpacing() != 0 || font.letterSpacing() != 0
        || (font.stretch() != 0 && font.stretch() != QFont::Unstretched)) return {};
    const qreal pixels = font.pixelSize() > 0 ? font.pixelSize() : font.pointSizeF() * dpi / 72;
    if (!(pixels > 0 && pixels <= 4096)) return {};

    // 导航按字取整，普通卡片行保留 GTK 正文的分数字形位置。两者都保留分数基线。
    auto context = pango_font_map_create_context(pango_cairo_font_map_get_default());
    auto options = cairo_font_options_create();
    cairo_font_options_set_hint_metrics(options, CAIRO_HINT_METRICS_OFF);
    pango_cairo_context_set_font_options(context, options);
    cairo_font_options_destroy(options);
#if PANGO_VERSION_CHECK(1, 44, 0)
    pango_context_set_round_glyph_positions(context, roundPositions);
#else
    Q_UNUSED(roundPositions)
#endif
    Line line;
    line.layout.reset(pango_layout_new(context), [](PangoLayout *value) { g_object_unref(value); });
    g_object_unref(context);
    auto layout = line.layout.data();
    auto desc = pango_font_description_new();
    pango_font_description_set_family(desc, font.family().toUtf8().constData());
    pango_font_description_set_weight(desc, weight(font));
    pango_font_description_set_style(desc, font.italic() ? PANGO_STYLE_ITALIC : PANGO_STYLE_NORMAL);
    pango_font_description_set_absolute_size(desc, qRound(pixels * PANGO_SCALE));
    pango_layout_set_font_description(layout, desc);
    pango_font_description_free(desc);
    pango_layout_set_text(layout, text.toUtf8().constData(), -1);
    pango_layout_get_pixel_size(layout, &line.width, &line.height);
    line.baseline = pango_layout_get_baseline(layout) / qreal(PANGO_SCALE);
    if (line.width < 1 || line.height < 1 || line.baseline <= 0 || line.baseline > line.height
        || pango_layout_get_line_count(layout) != 1
        || pango_layout_get_unknown_glyphs_count(layout) != 0) return {};
    return line;
}

inline QImage raster(const Line &line, qreal scale, const QColor &ink)
{
    if (!line.layout || !ink.isValid() || !(scale > 0 && scale <= 64)
        || line.width * scale > 4096 || line.height * scale > 4096) return {};
    const int width = qCeil(line.width * scale), height = qCeil(line.height * scale);
    if (width < 1 || height < 1 || width * height > 4 * 1024 * 1024) return {};
    QImage image(width, height, QImage::Format_ARGB32_Premultiplied);
    if (image.isNull()) return {};
    image.fill(Qt::transparent);
    image.setDevicePixelRatio(scale);
    auto target = cairo_image_surface_create_for_data(image.bits(), CAIRO_FORMAT_ARGB32,
                                                      width, height, image.bytesPerLine());
    auto paint = cairo_create(target);
    cairo_scale(paint, scale, scale);
    cairo_set_source_rgba(paint, ink.redF(), ink.greenF(), ink.blueF(), ink.alphaF());
    pango_cairo_show_layout(paint, line.layout.data());
    const bool ok = cairo_status(paint) == CAIRO_STATUS_SUCCESS;
    cairo_destroy(paint);
    cairo_surface_destroy(target);
    return ok ? image : QImage();
}
#endif
}
