// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <QPainter>
#include <QRadialGradient>

namespace KnobShadow {
constexpr int margin = 4;
constexpr int offset = 2;

// Adwaita's 4px blur falls off faster at 1x than at 2x. Interpolate the
// measured opacity around the edge so fractional scales stay continuous.
inline void draw(QPainter *p, QPointF center, qreal radius, qreal scale)
{
    const qreal extent = radius + margin;
    const qreal t = qBound(qreal(0), scale - 1, qreal(1));
    QRadialGradient gradient(center, extent);
    auto stop = [&](int distance, int low, int high) {
        gradient.setColorAt(qMax(qreal(0), radius + distance) / extent,
                            QColor(0, 0, 6, qRound(low + t * (high - low))));
    };
    stop(-4, 51, 51);
    stop(-2, 46, 44);
    stop(-1, 36, 35);
    stop( 0, 23, 24);
    stop( 1, 11, 13);
    stop( 2,  3,  6);
    stop( 3,  0,  2);
    stop( 4,  0,  0);
    p->fillRect(QRectF(center.x() - extent, center.y() - extent,
                       extent * 2, extent * 2), gradient);
}
} // namespace KnobShadow
