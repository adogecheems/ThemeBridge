// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QFontMetricsF>
#include <QPainter>
#include <QQuickPaintedItem>
#include <QQuickWindow>
#ifdef THEMEBRIDGE_NAVIGATION_PANGO
#include <pango/pangocairo.h>
#endif

// 图像只保存本项当前文字的透明图层，控件仍持有键鼠、焦点与无障碍名称。
// 在界面线程完成排版与栅格化，场景图线程只合成已完成的图层。
class NavigationText : public QQuickPaintedItem
{
    Q_OBJECT
    Q_PROPERTY(QString text MEMBER text NOTIFY textChanged)
    Q_PROPERTY(QFont font MEMBER font NOTIFY fontChanged)
    Q_PROPERTY(QColor color MEMBER color NOTIFY colorChanged)
    Q_PROPERTY(bool themeBridgePaintedText READ painted CONSTANT)

    QString text;
    QFont font;
    QColor color;
    QImage image;

    void shape()
    {
        if (!isComponentComplete()) return;
        image = {};
#ifdef THEMEBRIDGE_NAVIGATION_PANGO
        // 标准单行之外的应用字距、装饰与断行要求由 Qt 原生排版保留。
        const auto special = QFont::StretchResolved | QFont::WordSpacingResolved | QFont::LetterSpacingResolved;
        if (window() && !text.isEmpty() && text.size() <= 1024 && !(font.resolveMask() & special)
            && !text.contains(QChar::LineFeed) && !text.contains(QChar::ParagraphSeparator)
            && font.capitalization() == QFont::MixedCase && !font.underline()
            && !font.strikeOut() && !font.overline())
            rasterize(window()->effectiveDevicePixelRatio());
#endif
        if (image.isNull()) {
            setImplicitSize(0, 0);
            setBaselineOffset(0);
        }
        update();
    }

#ifdef THEMEBRIDGE_NAVIGATION_PANGO
    void rasterize(qreal scale)
    {
        auto context = pango_font_map_create_context(pango_cairo_font_map_get_default());
        auto options = cairo_font_options_create();
        cairo_font_options_set_hint_metrics(options, CAIRO_HINT_METRICS_OFF);
        pango_cairo_context_set_font_options(context, options);
        cairo_font_options_destroy(options);

        auto line = pango_layout_new(context);
        g_object_unref(context);
        auto desc = pango_font_description_new();
        pango_font_description_set_family(desc, font.family().toUtf8().constData());
        // 采用设置导航的默认强调字重。应用已指定字重时保留应用选择。
        const bool standard = font.weight() == QFont::Normal && !(font.resolveMask() & QFont::WeightResolved);
        pango_font_description_set_weight(desc, standard ? PANGO_WEIGHT_BOLD : static_cast<PangoWeight>(font.weight()));
        pango_font_description_set_style(desc, font.italic() ? PANGO_STYLE_ITALIC : PANGO_STYLE_NORMAL);
        const qreal pixels = font.pixelSize() > 0 ? font.pixelSize()
                          : font.pointSizeF() * QFontMetricsF(font).fontDpi() / 72;
        pango_font_description_set_absolute_size(desc, qRound(pixels * PANGO_SCALE));
        pango_layout_set_font_description(line, desc);
        pango_font_description_free(desc);
        pango_layout_set_text(line, text.toUtf8().constData(), -1);

        int w, h;
        pango_layout_get_pixel_size(line, &w, &h);
        const int width = qCeil(w * scale), height = qCeil(h * scale);
        if (width > 0 && height > 0 && width <= 4096 && height <= 4096
            && width * height <= 4 * 1024 * 1024 && pango_layout_get_line_count(line) == 1) {
            QImage layer(width, height, QImage::Format_ARGB32_Premultiplied);
            if (!layer.isNull()) {
                layer.fill(Qt::transparent);
                layer.setDevicePixelRatio(scale);
                auto target = cairo_image_surface_create_for_data(layer.bits(), CAIRO_FORMAT_ARGB32,
                                                                  width, height, layer.bytesPerLine());
                auto paint = cairo_create(target);
                cairo_scale(paint, scale, scale);
                cairo_set_source_rgba(paint, color.redF(), color.greenF(), color.blueF(), color.alphaF());
                pango_cairo_show_layout(paint, line);
                if (cairo_status(paint) == CAIRO_STATUS_SUCCESS) {
                    image = layer;
                    setBaselineOffset(pango_layout_get_baseline(line) / qreal(PANGO_SCALE));
                    setImplicitSize(w, h);
                }
                cairo_destroy(paint);
                cairo_surface_destroy(target);
            }
        }
        g_object_unref(line);
    }
#endif
protected:
    void componentComplete() override
    {
        QQuickPaintedItem::componentComplete();
        shape();
    }

    void itemChange(ItemChange change, const ItemChangeData &data) override
    {
        QQuickPaintedItem::itemChange(change, data);
        if (change == ItemDevicePixelRatioHasChanged || (change == ItemSceneChange && data.window))
            shape();
    }

public:
    NavigationText()
    {
        connect(this, &NavigationText::textChanged, this, &NavigationText::shape);
        connect(this, &NavigationText::fontChanged, this, &NavigationText::shape);
        connect(this, &NavigationText::colorChanged, this, &NavigationText::shape);
    }

    bool painted() const { return true; }
    void paint(QPainter *painter) override { painter->drawImage(QPointF(), image); }

signals:
    void textChanged();
    void fontChanged();
    void colorChanged();
};
