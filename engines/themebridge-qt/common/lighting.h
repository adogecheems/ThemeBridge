// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "tokens.h"
#include <QPainter>
#include <QPainterPath>
#include <QVariantMap>
#include <cmath>

// Widgets 和 Quick 共用坐标、裁切、绘制顺序和状态反馈。仅处理通过快照校验的层。
namespace ControlLighting {
inline int margin(const QVariantMap &shadow)
{
    return shadow.value("blur").toInt() + qMax(qAbs(shadow.value("x").toInt()), qAbs(shadow.value("y").toInt()));
}

inline QPainterPath shape(QRectF bounds, qreal radius)
{
    QPainterPath path;
    if (!bounds.isEmpty()) {
        const qreal r = qBound(qreal(0), radius, qMin(bounds.width(), bounds.height()) / 2);
        path.addRoundedRect(bounds, r, r);
    }
    return path;
}

inline void shadow(QPainter *p, const QRectF &rect, qreal radius, const QVariantMap &layer, bool inset)
{
    const auto offset = QPointF(layer.value("x").toInt(), layer.value("y").toInt());
    const int blur = layer.value("blur").toInt();
    const int extent = margin(layer) + 1;
    const auto bounds = rect.adjusted(-extent, -extent, extent, extent);
    QPainterPath outside;
    outside.addRect(bounds);
    const auto mask = shape(rect, radius);
    p->save();
    p->setRenderHint(QPainter::Antialiasing);
    p->setClipPath(inset ? mask : outside.subtracted(mask), Qt::IntersectClip);
    auto color = QColor(layer.value("color").toString());
    // 按物理像素分层平滑阴影边缘。每层权重取该像素中心的正态累积分布，
    // 由剩余透射率计算实际透明度。截断在作者指定的范围，避免改变点击范围。
    const qreal opacity = layer.value("opacity").toInt() / 100.;
    const auto scale = qBound(qreal(1), p->device()->devicePixelRatioF(), qreal(3));
    const int steps = qRound(blur * scale);
    qreal previous = 0;
    for (int step = steps; step >= -steps; --step) {
        const qreal t = steps ? (step - 0.5) / steps : 0;
        const qreal weight = steps ? 0.5 * std::erfc(1.8 * t) : 1;
        const qreal alpha = opacity * weight;
        color.setAlphaF((alpha - previous) / (1 - previous));
        previous = alpha;
        const qreal grow = (inset ? -step : step) / scale;
        auto edge = shape(rect.translated(offset).adjusted(-grow, -grow, grow, grow), radius + grow);
        if (inset) {
            edge.setFillRule(Qt::OddEvenFill);
            edge.addRect(bounds);
        }
        p->fillPath(edge, color);
    }
    p->restore();
}

inline void gradient(QPainter *p, const QRectF &rect, qreal radius, const QVariantMap &lighting,
                     bool hovered, bool down)
{
    const auto layer = lighting.value("gradient").toMap();
    const auto direction = layer.value("direction").toString();
    const bool horizontal = direction == "right" || direction == "left";
    const bool reverse = (direction == "left" || direction == "up") != down;
    const auto end = horizontal ? rect.topRight() : rect.bottomLeft();
    QLinearGradient fill(rect.topLeft(), end);
    const int percent = down ? ThemeBridgeVisual::buttonPress : hovered ? ThemeBridgeVisual::buttonHover : 0;
    const auto tint = lighting.value("tint").value<QColor>();
    auto stop = [&](const char *name) {
        QColor color(layer.value(name).toString());
        auto mix = [percent](int a, int b) { return (a * (100 - percent) + b * percent + 50) / 100; };
        color.setRgb(mix(color.red(), tint.red()), mix(color.green(), tint.green()), mix(color.blue(), tint.blue()));
        color.setAlphaF(layer.value("opacity").toInt() / 100.);
        return color;
    };
    fill.setColorAt(0, stop(reverse ? "to" : "from"));
    fill.setColorAt(1, stop(reverse ? "from" : "to"));
    p->save();
    p->setRenderHint(QPainter::Antialiasing);
    p->fillPath(shape(rect, radius), fill);
    p->restore();
}
}
