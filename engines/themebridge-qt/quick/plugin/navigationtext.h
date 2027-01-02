// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QFontMetricsF>
#include <QPainter>
#include <QQuickPaintedItem>
#include <QQuickWindow>
#include "../../common/navigationglyphs.h"

// 图像只保存本项当前文字的透明图层，控件仍持有键鼠、焦点与无障碍名称。
// 在界面线程完成排版与栅格化，场景图线程只合成已完成的图层。
class NavigationText : public QQuickPaintedItem
{
    Q_OBJECT
    Q_PROPERTY(QString text MEMBER text NOTIFY textChanged)
    Q_PROPERTY(QFont font MEMBER font NOTIFY fontChanged)
    Q_PROPERTY(QColor color MEMBER color NOTIFY colorChanged)
    Q_PROPERTY(bool cardLabel MEMBER cardLabel NOTIFY cardLabelChanged)
    Q_PROPERTY(bool themeBridgePaintedText READ painted NOTIFY paintedChanged)

    QString text;
    QFont font;
    QColor color;
    bool cardLabel = false;
    QImage image;

    void shape()
    {
        if (!isComponentComplete()) return;
        const bool wasPainted = painted();
        image = {};
#ifdef THEMEBRIDGE_NAVIGATION_PANGO
        if (window() && (!cardLabel || ThemeBridgeGlyphs::inheritedRow(font, text))) {
            auto label = font;
            if (!cardLabel && font.weight() == QFont::Normal && !(font.resolveMask() & QFont::WeightResolved))
                label.setBold(true);
            const auto line = ThemeBridgeGlyphs::shape(label, QFontMetricsF(font).fontDpi(), text, !cardLabel);
            image = ThemeBridgeGlyphs::raster(line, window()->effectiveDevicePixelRatio(), color);
            if (!image.isNull()) {
                setBaselineOffset(line.baseline);
                setImplicitSize(line.width, line.height);
            }
        }
#endif
        if (image.isNull()) {
            setImplicitSize(0, 0);
            setBaselineOffset(0);
        }
        if (wasPainted != painted()) emit paintedChanged();
        update();
    }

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
        connect(this, &NavigationText::cardLabelChanged, this, &NavigationText::shape);
    }

    bool painted() const { return !image.isNull(); }
    void paint(QPainter *painter) override { painter->drawImage(QPointF(), image); }

signals:
    void paintedChanged();
    void textChanged();
    void fontChanged();
    void colorChanged();
    void cardLabelChanged();
};
