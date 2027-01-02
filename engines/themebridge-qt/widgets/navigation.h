// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "../common/tokens.h"
#include <QListView>
#include <QPointer>
#include <QPersistentModelIndex>
#include <QStyleOptionViewItem>
#include <QJsonObject>
#include <QColor>

struct ThemeBridgeColors;

namespace WidgetNavigation {
inline constexpr QFont::Weight formWeight()
{
    constexpr int weight = ThemeBridgeVisual::formStrongWeight;
#if QT_VERSION >= QT_VERSION_CHECK(6, 0, 0)
    return static_cast<QFont::Weight>(weight);
#else
    // Qt 5 的字重不是 OpenType 数值，要按 100 到 900 各档映射。
    constexpr QFont::Weight levels[] = {QFont::Thin, QFont::ExtraLight, QFont::Light, QFont::Normal,
        QFont::Medium, QFont::DemiBold, QFont::Bold, QFont::ExtraBold, QFont::Black};
    static_assert(weight >= 100 && weight <= 900 && weight % 100 == 0);
    return levels[weight / 100 - 1];
#endif
}

void publish(const ThemeBridgeColors &colors, bool refresh);
const QJsonObject &currentLayout();
class SettingsLayout;
struct Surface {
    QColor window, card, text, button, border, accent, onAccent;
    int radius, cardRadius, stroke;
    QColor background(bool primary, bool hover, bool pressed) const;
};

// 只对启用表单绘制的页面返回已求值的颜色与描边，普通应用沿用原生入口。
const Surface *settingsPaint();
const Surface *controlPaint(const QWidget *widget);
struct Boxes {
    QRect row, icon, label, focus;
    QSize request;
    qreal baseline;
};

// 保留列表、模型、标准委托与可访问性。样式负责框与像素，列表按同一框布局并命中。
class Settings final : public QObject
{
    Q_OBJECT
    QListView *view;
    struct PaintRecord {
        QRect rect;
        qreal baseline;
    };
    mutable QHash<int, PaintRecord> painted;
    bool horizontal;
    QPalette originalPalette;
    QPointer<SettingsLayout> form;
    QJsonObject values, states;
    int originalSpacing;
    int managedWidth = 0, managedHeight = 0;
    QSize originalMinimum;
    QPointer<QAbstractItemDelegate> originalDelegate, delegate;
    int spacing() const;
    void installForm();
    bool keyboard = false;
    bool dispatching = false;
    QPersistentModelIndex pointerDown, keyDown, hovered;

    int metric(const char *name) const { return values.value(name).toInt(); }
    bool eventFilter(QObject *object, QEvent *event) override;
    QString state(const QStyleOptionViewItem &item, bool &focus) const;

public:
    explicit Settings(QListView *list);
    Q_INVOKABLE double paintedBaseline(int row) const;
    void restore();
    void requestSize();
    int frame() const;
    Boxes boxes(const QStyleOptionViewItem &item) const;
    void paint(const QStyleOptionViewItem &item, QPainter *painter) const;
};

Settings *lookup(const QWidget *widget);
const QJsonObject *controlLayout(const QWidget *widget);
QSize textRequest(const QFont &font, int dpi, const QString &text, const QWidget *formAction = nullptr);
bool drawFormLabel(QPainter *painter, const QWidget *widget, const QString &text, const QRect &rect,
                   Qt::LayoutDirection direction, Qt::Alignment alignment, const QColor &ink);
void install(QWidget *widget);
}
