// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QPainter>

namespace CardShadow {
constexpr int margin = 8;

// 在卡片外侧按原生浅色窗口取样。轮廓、短投影和长投影叠加后的
// 透明度按逻辑像素分层，双倍缩放与软件渲染器共用同一条衰减曲线。
inline void paint(QPainter *p, QRectF card, qreal radius, QColor contrastWindow = {})
{
    struct Layer { int side; qreal top, bottom; int alpha; };
    p->save();
    p->setRenderHint(QPainter::Antialiasing);
    p->setPen(Qt::NoPen);
    if (contrastWindow.isValid()) {
        // 高对比度细边位于行外。先合成窗口和前景，再叠加卡片本身的投影。
        const auto outline = card.adjusted(-1, -1, 1, 1);
        const bool dark = contrastWindow.lightnessF() < .5;
        p->setBrush(contrastWindow);
        p->drawRoundedRect(outline, radius, radius);
        p->setBrush(dark ? QColor(255, 255, 255, 128) : QColor(0, 0, 6, 102));
        p->drawRoundedRect(outline, radius, radius);
    }
    const auto draw = [&](const Layer &layer) {
        const auto box = card.adjusted(-layer.side, -layer.top, layer.side, layer.bottom);
        p->setBrush(QColor(0, 0, 6, layer.alpha));
        p->drawRoundedRect(box, radius + layer.side, radius + layer.side);
    };
    draw({5, 4, 7, 1});
    draw({4, 3, 5, 2});
    draw({3, contrastWindow.isValid() ? 1.5 : 2., 4, 2});
    draw({2, 1, 2, 5});
    draw({1, 0, 3, 5});
    if (contrastWindow.isValid()) {
        // 细边替换普通的暗轮廓。短投影在上下边界保留半像素的过渡。
        draw({0, 0, 1.5, 2});
        draw({0, 0, 1, 2});
        draw({0, 0, .5, 1});
    } else {
        draw({3, 2, 4, 2});
        draw({1, 1, 1, 8});
    }
    p->restore();
}
}
