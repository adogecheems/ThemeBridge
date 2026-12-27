// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QPainter>

namespace CardShadow {
constexpr int margin = 8;

// 在卡片外侧按原生浅色窗口取样。轮廓、短投影和长投影叠加后的
// 透明度按逻辑像素分层，双倍缩放与软件渲染器共用同一条衰减曲线。
inline void paint(QPainter *p, QRectF card, qreal radius)
{
    struct Layer { int side, top, bottom, alpha; };
    static constexpr Layer layers[] = {
        {5, 4, 7, 1}, {4, 3, 5, 2}, {3, 2, 4, 2},
        {2, 1, 2, 5}, {1, 0, 3, 5}, {1, 1, 1, 8},
    };
    p->save();
    p->setRenderHint(QPainter::Antialiasing);
    p->setPen(Qt::NoPen);
    for (const auto &layer : layers) {
        const auto box = card.adjusted(-layer.side, -layer.top, layer.side, layer.bottom);
        p->setBrush(QColor(0, 0, 6, layer.alpha));
        p->drawRoundedRect(box, radius + layer.side, radius + layer.side);
    }
    p->restore();
}
}
