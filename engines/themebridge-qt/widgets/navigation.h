// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QListView>
#include <QPointer>
#include <QPersistentModelIndex>
#include <QStyleOptionViewItem>
#include <QJsonObject>

namespace WidgetNavigation {
class SettingsLayout;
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
    QPointer<SettingsLayout> form;
    QJsonObject values, states;
    int originalSpacing;
    int managedWidth = 0, managedHeight = 0;
    QSize originalMinimum;
    QPointer<QAbstractItemDelegate> originalDelegate, delegate;
    int spacing() const;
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
QSize textRequest(const QFont &font, int dpi, const QString &text);
void install(QWidget *widget);
}
