// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "base.h"

class ComplexStyle : public ThemeBridgeBase
{
protected:
    static void drawKnob(QPainter *painter, const QRectF &bounds, const QColor &color,
                         bool shadow, const QColor &rim = {});
    static void clipTrack(QPainter *painter, const QRectF &track, const QRectF &knob);
public:
    int pixelMetric(PixelMetric metric, const QStyleOption *option = nullptr,
                    const QWidget *widget = nullptr) const override;
    QSize sizeFromContents(ContentsType type, const QStyleOption *option,
                           const QSize &contents, const QWidget *widget = nullptr) const override;
    QRect subControlRect(ComplexControl control, const QStyleOptionComplex *option,
                         SubControl sub, const QWidget *widget = nullptr) const override;
    SubControl hitTestComplexControl(ComplexControl control, const QStyleOptionComplex *option,
                                     const QPoint &point, const QWidget *widget = nullptr) const override;
    void drawComplexControl(ComplexControl control, const QStyleOptionComplex *option,
                            QPainter *painter, const QWidget *widget = nullptr) const override;
};
