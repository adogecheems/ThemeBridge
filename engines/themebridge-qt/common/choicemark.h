// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "tokens.h"
#include <QPainter>

namespace ThemeBridgeVisual {
// 两个笔画交接处只覆盖一次。保留分数笔宽，避免单倍缩放时矩形先取整再旋转。
inline void drawChoiceMark(QPainter *painter, const QRectF &rect, QColor ink, bool partial)
{
    const qreal unit = qMin(rect.width(), rect.height()) / formMarkSize;
    if (unit <= 0) return;
    painter->save();
    painter->setRenderHint(QPainter::Antialiasing);
    painter->translate(rect.center());
    painter->scale(unit, unit);
    painter->translate(-formMarkSize / 2.0, -formMarkSize / 2.0);
    painter->setPen(QPen(ink, formMarkStroke, Qt::SolidLine, Qt::RoundCap, Qt::RoundJoin));
    if (partial)
        painter->drawLine(formDash[0], formDash[1]);
    else
        painter->drawPolyline(formTick, 3);
    painter->restore();
}
}
