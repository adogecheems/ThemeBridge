// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "../common/navigation.h"
#include <QBoxLayout>
#include <QApplication>
#include <QLineEdit>
#include <QDialogButtonBox>
#include <QLabel>
#include <QAbstractSlider>
#include <QSlider>
#include <QScrollBar>
#include <QTextDocument>
#include <QPainterPath>
#include "navigation.h"
#include <QCheckBox>
#include <QRadioButton>
#include <QPushButton>
#include <QFormLayout>
#include <QGroupBox>
#include <QPointer>
#include <QMainWindow>
#include <QSplitter>
#include <QToolBar>
#include <QScrollArea>
#include <QComboBox>
#include <QAbstractItemView>
#include <QStyledItemDelegate>
#include <QAbstractSpinBox>
#include <functional>

namespace WidgetNavigation {
// 通过标签的 buddy 识别原生表单行。只调整与设置导航同页的表单，保留布局的伸缩和断行。
class SettingsLayout final : public QObject
{
    QVector<std::function<void()>> changes;
    const QJsonObject layout;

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
            if (!guard || guard->minimumHeight() != minimum) return;
            guard->setMinimumHeight(old);
            // QLabel 会在字体传播时把当时的最小高度缓存为自然请求。
            if (qobject_cast<QLabel *>(guard.data())) {
                QEvent reset(QEvent::StyleChange);
                QApplication::sendEvent(guard, &reset);
            }
        });
        control->setMinimumHeight(minimum);
    }

    // Qt 5 的下拉委托不经过 CT_ItemViewItem。保留两版原生委托的
    // 分隔线、禁用状态和图标绘制，仅给普通选项补足主题的最小行高。
    class ComboRows final : public QStyledItemDelegate
    {
        QPointer<QAbstractItemDelegate> original;
        int minimum;
    public:
        ComboRows(QAbstractItemView *view, int height)
            : QStyledItemDelegate(view), original(view->itemDelegate()), minimum(height) {}

        QSize sizeHint(const QStyleOptionViewItem &option, const QModelIndex &index) const override
        {
            if (!original) return QStyledItemDelegate::sizeHint(option, index);
            auto size = original->sizeHint(option, index);
            if (!index.data(Qt::SizeHintRole).isValid()
                && index.data(Qt::AccessibleDescriptionRole).toString() != QLatin1String("separator"))
                size.setHeight(qMax(minimum, size.height()));
            return size;
        }

        void paint(QPainter *painter, const QStyleOptionViewItem &option,
                   const QModelIndex &index) const override
        {
            if (original) original->paint(painter, option, index);
            else QStyledItemDelegate::paint(painter, option, index);
        }
    };

    void popup(QComboBox *combo)
    {
        auto view = combo->view();
        auto original = view->itemDelegate();
        if (!original || original->parent() != view || !original->inherits("QComboBoxDelegate")) return;
        auto rows = new ComboRows(view, metric("controlHeight"));
        changes.append([guard = QPointer<QAbstractItemView>(view), saved = QPointer<QAbstractItemDelegate>(original),
                        managed = QPointer<ComboRows>(rows)] {
            if (guard && managed && guard->itemDelegate() == managed && saved)
                guard->setItemDelegate(saved);
            delete managed.data();
        });
        view->setItemDelegate(rows);
    }

    void manage(QWidget *widget)
    {
        const char *key = "_themeBridgeSettingsControl";
        if (metric("version") != 2 || widget->testAttribute(Qt::WA_StyleSheetTarget)
            || widget->property(key).isValid()) return;
        changes.append([guard = QPointer<QWidget>(widget), key] {
            if (!guard || !guard->property(key).toBool()) return;
            guard->setProperty(key, {});
            QEvent change(QEvent::StyleChange);
            QApplication::sendEvent(guard, &change);
        });
        widget->setProperty(key, true);
        // 清理控件构造阶段缓存的宿主尺寸和分组标题占位。
        QEvent change(QEvent::StyleChange);
        QApplication::sendEvent(widget, &change);
        if (auto combo = qobject_cast<QComboBox *>(widget); combo && controlPaint(combo)) popup(combo);
    }

    void background(QWidget *widget, const QColor &fill)
    {
        if (!widget || widget->testAttribute(Qt::WA_StyleSheetTarget)) return;
        const bool custom = widget->testAttribute(Qt::WA_SetPalette);
        const auto old = custom ? widget->palette() : QPalette();
        const bool fillBefore = widget->autoFillBackground();
        auto palette = widget->palette();
        palette.setColor(QPalette::Window, fill);
        palette.setColor(QPalette::Base, fill);
        palette.setColor(QPalette::WindowText, settingsPaint()->text);
        widget->setPalette(palette);
        widget->setAutoFillBackground(true);
        changes.append([guard = QPointer<QWidget>(widget), old, fillBefore, palette] {
            if (!guard) return;
            if (guard->autoFillBackground()) guard->setAutoFillBackground(fillBefore);
            if (guard->palette() == palette) guard->setPalette(old);
        });
    }

    void control(QWidget *widget)
    {
        if (settingsPaint() && qobject_cast<QSlider *>(widget)) manage(widget);
        if (qobject_cast<QComboBox *>(widget) || qobject_cast<QAbstractSpinBox *>(widget)
            || qobject_cast<QPushButton *>(widget) || qobject_cast<QLineEdit *>(widget)
            || qobject_cast<QRadioButton *>(widget))
            manage(widget);
    }

    // 数值后缀由应用实时更新。仅当逻辑行框仍能容纳 Qt 的实际字形时，
    // 才能缩小 Qt 为整数字号多留的空白。保留整行原生字体与复制行为。
    struct ValueLabel {
        QPointer<QLabel> label;
        int managed = QWIDGETSIZE_MAX;
        QString previous;

        void update()
        {
            if (!label || label->maximumWidth() != managed) return;
            const auto text = label->text();
            const auto key = label->font().key() + QChar(0) + text;
            if (key == previous) return;
            previous = key;
            int width = QWIDGETSIZE_MAX;
            if (!text.isEmpty() && text.size() <= 1024 && !label->wordWrap()
                && !label->buddy() && label->indent() <= 0
                && label->textFormat() != Qt::RichText && !Qt::mightBeRichText(text)
                && !text.contains('\n') && !label->frameWidth()) {
                const auto metrics = label->fontMetrics();
                const int advance = textRequest(label->font(), metrics.fontDpi(), text).width();
                // Qt 6 的 tightBoundingRect 包含抗锯齿边缘外侧的额外整像素。
                // 直接核对矢量轮廓，长文本或字形越界时回到原生自然宽度。
                QPainterPath glyphs;
                glyphs.addText(QPointF(), label->font(), text);
                const auto ink = glyphs.boundingRect();
                const auto margins = label->contentsMargins();
                const int request = advance + margins.left() + margins.right() + 2 * label->margin();
                const auto alignment = QStyle::visualAlignment(label->layoutDirection(), label->alignment());
                if (alignment.testFlag(Qt::AlignLeft) && !ink.isEmpty() && ink.left() >= 0
                    && ink.right() <= advance && request < label->sizeHint().width())
                    width = qMax(label->minimumWidth(), request);
            }
            if (width == managed) return;
            managed = width;
            label->setMaximumWidth(width);
        }
    };

    QVector<ValueLabel> suffixes;
    void valueLabels(QGroupBox *group, QHBoxLayout *row, QWidget *field)
    {
        if (metric("version") != 2 || !qobject_cast<QAbstractSlider *>(field)) return;
        for (int i = row->indexOf(field) + 1; i < row->count(); ++i) {
            auto label = qobject_cast<QLabel *>(row->itemAt(i)->widget());
            if (!label || label->maximumWidth() != QWIDGETSIZE_MAX || label->minimumWidth()
                || label->testAttribute(Qt::WA_StyleSheetTarget)) continue;
            suffixes.append(ValueLabel{label, QWIDGETSIZE_MAX, {}});
            suffixes.last().update();
            group->installEventFilter(this);
        }
    }

    void form(QGroupBox *group)
    {
        if (auto form = qobject_cast<QFormLayout *>(group->layout())) {
            if (form->rowCount() < 2) return;
            manage(group);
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
                    if (auto widget = item->widget()) {
                        control(widget);
                        height(widget, qobject_cast<QCheckBox *>(widget) ? row : field);
                    }
            }
            return;
        }
        auto rows = qobject_cast<QVBoxLayout *>(group->layout());
        if (!rows) return;
        auto action = metric("actionHeight");
        auto field = metric("controlHeight");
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
        manage(group);
        int pad = metric("actionPadding");
        for (int i = 0; i < rows->count(); ++i) {
            auto item = rows->itemAt(i);
            if (auto check = qobject_cast<QCheckBox *>(item->widget())) {
                manage(check);
                height(check, action);
                continue;
            }
            auto row = qobject_cast<QHBoxLayout *>(item->layout());
            if (!row || !row->count()) continue;
            auto label = qobject_cast<QLabel *>(row->itemAt(0)->widget());
            if (!label || !label->buddy() || row->indexOf(label->buddy()) < 0) continue;
            // 标签到字段使用行距参数，字段尾部的同组控件使用按钮间距。
            const int gap = metric("actionSpacing");
            const int spacingValue = metric("version") == 2 ? qMin(gap, metric("buttonSpacing")) : gap;
            spacing(row, spacingValue);
            if (gap > spacingValue) {
                auto space = new QSpacerItem(gap - spacingValue, 0, QSizePolicy::Fixed, QSizePolicy::Minimum);
                row->insertSpacerItem(1, space);
                changes.append([guard = QPointer<QHBoxLayout>(row), space] {
                    if (!guard) return;
                    for (int j = 0; j < guard->count(); ++j)
                        if (guard->itemAt(j) == space) delete guard->takeAt(j);
                });
            }
            valueLabels(group, row, label->buddy());
            // 大字模式的按钮可能要求更高的文字框。先满足这一行最高的自然请求，
            // 再平分剩余留白，防止每行的多余像素逐行累计。
            int content = field;
            for (int j = 0; j < row->count(); ++j) {
                auto child = row->itemAt(j);
                if (auto widget = child->widget()) control(widget);
                content = qMax(content, child->sizeHint().height());
                content = qMax(content, child->minimumSize().height());
            }
            // 让整行控件共享中心。奇数自然高度向上补足一像素，行高不足时仍可增高。
            if (content < action && (action - content) % 2) ++content;
            for (int j = 0; j < row->count(); ++j)
                if (auto child = row->itemAt(j)->widget()) height(child, content);
            int remaining = qMax(0, action - content);
            int edge = metric("version") == 2 ? pad : 0;
            margins(row, {edge, remaining / 2, edge, remaining - remaining / 2});
        }
        spacing(rows, 0);
        margins(rows, metric("version") == 2 ? QMargins() : QMargins(pad, 0, pad, 0));
    }

    void columns(QWidget *page, QWidget *content, QLayout *columns)
    {
        margins(page->layout(), {});
        spacing(page->layout(), 0);
        spacing(columns, metric("columnSpacing"));
        if (auto scroll = qobject_cast<QScrollArea *>(content)) {
            if (scroll->frameShape() == QFrame::StyledPanel) {
                changes.append([guard = QPointer<QScrollArea>(scroll), old = scroll->frameStyle()] {
                    if (guard && guard->frameShape() == QFrame::NoFrame) guard->setFrameStyle(old);
                });
                scroll->setFrameShape(QFrame::NoFrame);
            }
            auto body = scroll->widget() ? scroll->widget()->layout() : nullptr;
            if (body && body->count() >= 2) {
                auto list = qobject_cast<QListView *>(body->itemAt(0)->widget());
                if (list && list->viewMode() == QListView::IconMode) {
                    margins(body, {});
                    spacing(body, 0);
                }
            }
        }
    }

    QPointer<QToolBar> header;
    QPointer<QLabel> title;
    Qt::Alignment oldAlignment;
    QFont managedTitle;
    bool managedWeight = false;
    QPointer<QWidget> pane;
    int oldHeight = 0, barHeight = 0;

    // 只接管设置页显示期间的固定顶栏。多个顶栏或游离工具条由窗口自行布局。
    void chrome(QWidget *page)
    {
        auto window = qobject_cast<QMainWindow *>(page->window());
        if (!window || !window->centralWidget() || !window->centralWidget()->isAncestorOf(page)) return;
        for (auto tool : window->findChildren<QToolBar *>(QString(), Qt::FindDirectChildrenOnly)) {
            if (window->toolBarArea(tool) != Qt::TopToolBarArea || tool->isMovable() || tool->isFloating()) continue;
            if (header) {
                header = nullptr;
                break;
            }
            header = tool;
        }
        if (header) {
            if (settingsPaint()) {
                for (auto label : header->findChildren<QLabel *>(QString(), Qt::FindDirectChildrenOnly)) {
                    if (label->buddy() || label->testAttribute(Qt::WA_StyleSheetTarget)
                        || label->sizePolicy().horizontalPolicy() != QSizePolicy::Expanding) continue;
                    title = label;
                    oldAlignment = label->alignment();
                    break;
                }
            }
            oldHeight = header->minimumHeight();
            barHeight = qBound(oldHeight, metric("barHeight"), header->maximumHeight());
        }
        auto parent = page->parentWidget();
        if (parent && qobject_cast<QSplitter *>(parent->parentWidget())) {
            pane = parent;
            pane->installEventFilter(this);
        }
        if (!header && !pane) return;
        page->installEventFilter(this);
        if (page->isVisible()) activate(true);
    }

    void alignPane()
    {
        if (!pane || !static_cast<QWidget *>(parent())->isVisible()) return;
        auto split = qobject_cast<QSplitter *>(pane->parentWidget());
        if (!split || !split->isRightToLeft() || split->orientation() != Qt::Horizontal) return;
        // 分隔条隐藏后，部分 Qt 版本仍把独占视口的 RTL 栏放到右边界之外。
        // 依据两层实测内容框对齐，保留多栏时的拖动位置和应用请求的宽度。
        const auto available = split->contentsRect();
        if (pane->size() == available.size() && pane->x() > available.x() && pane->y() == available.y())
            pane->move(available.topLeft());
    }

    void activate(bool active)
    {
        if (header && header->minimumHeight() == (active ? oldHeight : barHeight))
            header->setMinimumHeight(active ? barHeight : oldHeight);
        if (header && settingsPaint()) {
            header->setProperty("_themeBridgeSettingsHeader", active ? QVariant(true) : QVariant());
            if (title) {
                if (title->alignment() == (active ? oldAlignment : Qt::AlignCenter))
                    title->setAlignment(active ? Qt::AlignCenter : oldAlignment);
                // 只覆盖继承的字重。离开设置页时保留应用随后指定的字体。
                if (active && !title->testAttribute(Qt::WA_SetFont)) {
                    QFont font;
                    font.setWeight(formWeight());
                    title->setFont(font);
                    managedTitle = title->font();
                    managedWeight = true;
                } else if (!active && managedWeight) {
                    if (title->font() == managedTitle) title->setFont(QFont());
                    managedWeight = false;
                }
            }
            header->update();
        }
        if (active) alignPane();
    }

    bool eventFilter(QObject *object, QEvent *event) override
    {
        if (event->type() == QEvent::LayoutRequest)
            for (auto &entry : suffixes)
                if (entry.label && entry.label->parentWidget() == object) entry.update();
        if (object == parent() && (event->type() == QEvent::Show || event->type() == QEvent::Hide))
            activate(event->type() == QEvent::Show);
        if (object == pane && (event->type() == QEvent::Move || event->type() == QEvent::Resize))
            alignPane();
        return false;
    }

public:
    SettingsLayout(QWidget *page, QWidget *content, QLayout *split)
        : QObject(page), layout(ThemeBridgeNavigation::formLayout(currentLayout(), page->font()))
    {
        // 保留原有控件树、Tab 顺序与滚动视口。应用的上限和长文字请求优先。
        int pad = metric("actionPadding");
        if (!page->layout()) return;
        const bool v2 = metric("version") == 2;
        if (v2) {
            columns(page, content, split);
            if (const auto paint = settingsPaint()) {
                background(page, paint->window);
                if (auto scroll = qobject_cast<QScrollArea *>(content)) {
                    background(scroll->viewport(), paint->window);
                    background(scroll->widget(), paint->window);
                }
            }
            chrome(page);
        } else {
            margins(page->layout(), {pad, pad, pad, pad});
            spacing(page->layout(), metric("actionSpacing"));
        }
        for (auto group : content->findChildren<QGroupBox *>())
            form(group);
        for (auto buttons : page->findChildren<QDialogButtonBox *>(QString(), Qt::FindDirectChildrenOnly)) {
            if (const auto paint = settingsPaint()) {
                manage(buttons);
                background(buttons, paint->card);
                if (!buttons->testAttribute(Qt::WA_StyledBackground)) {
                    buttons->setAttribute(Qt::WA_StyledBackground);
                    changes.append([guard = QPointer<QDialogButtonBox>(buttons)] {
                        if (guard) guard->setAttribute(Qt::WA_StyledBackground, false);
                    });
                }
            }
            spacing(buttons->layout(), metric("buttonSpacing"));
            if (v2) margins(buttons->layout(), {pad, pad, pad, pad});
            for (auto button : buttons->buttons()) {
                control(button);
                height(button, metric("controlHeight"));
            }
        }
    }

    void restore()
    {
        activate(false);
        for (const auto &entry : suffixes)
            if (entry.label && entry.label->maximumWidth() == entry.managed)
                entry.label->setMaximumWidth(QWIDGETSIZE_MAX);
        for (const auto &change : changes) change();
        delete this;
    }
};
}
