// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "../common/navigation.h"
#include <QBoxLayout>
#include <QDialogButtonBox>
#include <QLabel>
#include <QCheckBox>
#include <QPushButton>
#include <QFormLayout>
#include <QGroupBox>
#include <QPointer>
#include <QVBoxLayout>
#include <functional>

namespace WidgetNavigation {
// 通过标签的 buddy 识别原生表单行。只调整与设置导航同页的表单，保留布局的伸缩和断行。
class SettingsLayout final : public QObject
{
    QVector<std::function<void()>> changes;
    const QJsonObject &layout = ThemeBridgeNavigation::settingsLayout();

    int metric(const char *field) const { return layout.value(field).toInt(); }

    void spacing(QLayout *box, int value)
    {
        if (!box) return;
        changes.append([guard = QPointer<QLayout>(box), old = box->spacing(), value] {
            if (guard && guard->spacing() == value) guard->setSpacing(old);
        });
        box->setSpacing(value);
    }

    void margins(QLayout *box, QMargins value)
    {
        if (box->contentsMargins() == value) return;
        changes.append([guard = QPointer<QLayout>(box), old = box->contentsMargins(), value] {
            if (guard && guard->contentsMargins() == value) guard->setContentsMargins(old);
        });
        box->setContentsMargins(value);
    }

    void height(QWidget *control, int minimum)
    {
        minimum = qMin(control->maximumHeight(), minimum);
        if (control->minimumHeight() >= minimum) return;
        changes.append([guard = QPointer<QWidget>(control), old = control->minimumHeight(), minimum] {
            if (guard && guard->minimumHeight() == minimum) guard->setMinimumHeight(old);
        });
        control->setMinimumHeight(minimum);
    }

    void form(QGroupBox *group)
    {
        if (auto form = qobject_cast<QFormLayout *>(group->layout())) {
            if (form->rowCount() < 2) return;
            int row = metric("actionHeight");
            int field = metric("controlHeight");
            int padding = metric("actionPadding");
            int gap = metric("actionSpacing");
            int old = form->horizontalSpacing();
            int vertical = form->verticalSpacing();
            changes.append([guard = QPointer<QFormLayout>(form), old, vertical, gap] {
                if (guard && guard->horizontalSpacing() == gap) guard->setHorizontalSpacing(old);
                if (guard && guard->verticalSpacing() == 0) guard->setVerticalSpacing(vertical);
            });
            form->setHorizontalSpacing(gap);
            form->setVerticalSpacing(0);
            margins(form, {padding, 0, padding, 0});
            for (int i = 0; i < form->rowCount(); ++i) {
                if (auto item = form->itemAt(i, QFormLayout::LabelRole))
                    if (auto label = item->widget()) height(label, row);
                if (auto item = form->itemAt(i, QFormLayout::FieldRole))
                    if (auto control = item->widget())
                        height(control, qobject_cast<QCheckBox *>(control) ? row : field);
            }
            return;
        }
        auto rows = qobject_cast<QVBoxLayout *>(group->layout());
        if (!rows) return;
        auto action = metric("actionHeight");
        auto field = metric("controlHeight");
        int leading = (action - field) / 2;
        bool fields = false;
        for (int i = 0; i < rows->count(); ++i) {
            auto row = qobject_cast<QHBoxLayout *>(rows->itemAt(i)->layout());
            if (!row || !row->count()) continue;
            auto label = qobject_cast<QLabel *>(row->itemAt(0)->widget());
            if (label && label->buddy() && row->indexOf(label->buddy()) > 0) {
                fields = true;
                break;
            }
        }
        if (!fields) return;
        int pad = metric("actionPadding");
        for (int i = 0; i < rows->count(); ++i) {
            auto item = rows->itemAt(i);
            if (auto check = qobject_cast<QCheckBox *>(item->widget())) {
                height(check, action);
                continue;
            }
            auto row = qobject_cast<QHBoxLayout *>(item->layout());
            if (!row || !row->count()) continue;
            auto label = qobject_cast<QLabel *>(row->itemAt(0)->widget());
            if (!label || !label->buddy() || row->indexOf(label->buddy()) < 0) continue;
            spacing(row, metric("actionSpacing"));
            margins(row, {0, leading, 0, action - field - leading});
            for (int column = 1; column < row->count(); ++column)
                if (auto widget = row->itemAt(column)->widget())
                    if (!qobject_cast<QLabel *>(widget)) height(widget, field);
        }
        spacing(rows, 0);
        margins(rows, {pad, 0, pad, 0});
    }

public:
    SettingsLayout(QWidget *page, QWidget *content) : QObject(page)
    {
        // 保留原有控件树、Tab 顺序与滚动视口。应用的上限和长文字请求优先。
        int pad = metric("actionPadding");
        if (!page->layout()) return;
        margins(page->layout(), {pad, pad, pad, pad});
        spacing(page->layout(), metric("actionSpacing"));
        for (auto group : content->findChildren<QGroupBox *>())
            form(group);
        for (auto buttons : page->findChildren<QDialogButtonBox *>(QString(), Qt::FindDirectChildrenOnly)) {
            spacing(buttons->layout(), metric("buttonSpacing"));
            for (auto button : buttons->buttons()) height(button, metric("controlHeight"));
        }
    }

    void restore()
    {
        for (const auto &change : changes) change();
        delete this;
    }
};
}
