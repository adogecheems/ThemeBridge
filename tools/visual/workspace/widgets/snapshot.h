// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <QtWidgets>
#include <functional>
#include <optional>

using Object = QJsonObject;
using Array = QJsonArray;

static bool publish(const QString &path, const Object &snapshot)
{
    QSaveFile file(path);
    const QByteArray data = QJsonDocument(snapshot).toJson(QJsonDocument::Compact);
    return file.open(QIODevice::WriteOnly) && file.write(data) == data.size() && file.commit();
}

// 普通控件使用本身的可见矩形。表格行、标签和菜单项使用视图公开的子区域。
struct Frame {
    QWidget *window;
    Object objects, values;
    QString focus;
    QPointF cursor;

    void add(const QString &id, QWidget *widget, QRect area = {}, bool selected = false,
             bool current = false, QStringList states = {})
    {
        if (!widget || widget->window() != window || !widget->isVisible())
            return;
        const bool whole = area.isNull();
        const QRect region = whole ? widget->rect() : area;
        const QRect visible = region.intersected(widget->visibleRegion().boundingRect());
        if (visible.isEmpty()) return;
        const QPoint offset = widget->mapTo(window, QPoint());
        // QRect 包含最后一个整像素。先向下取整再测半开区间，不能把半像素四舍五入到相邻控件。
        const auto cell = QPoint(qFloor(cursor.x()), qFloor(cursor.y()));
        const bool over = visible.contains(widget->mapFromGlobal(cell)) && widget->underMouse();
        QPoint hit = visible.center();
        if (over) states << "hover";
        if (!widget->isEnabled()) states << "disabled";
        if (!window->isActiveWindow()) states << "inactive";
        if (const auto button = qobject_cast<QAbstractButton *>(widget)) {
            selected |= button->isChecked();
            if (button->isDown()) states << "pressed";
            if (qobject_cast<QCheckBox *>(widget) || qobject_cast<QRadioButton *>(widget)) {
                const QRect label = QStyle::alignedRect(button->layoutDirection(), Qt::AlignLeading | Qt::AlignVCenter,
                                                       button->sizeHint(), region);
                hit = label.intersected(visible).center();
            }
        } else if (!whole && over && (QApplication::mouseButtons() & Qt::LeftButton)) {
            states << "pressed";
        }
        if (auto entry = qobject_cast<QLineEdit *>(widget)) {
            if (entry->isReadOnly()) states << "readonly";
            if (entry->hasSelectedText()) states << "selection";
        }
        if (auto editor = qobject_cast<QPlainTextEdit *>(widget))
            if (editor->textCursor().hasSelection()) states << "selection";
        if (auto progress = qobject_cast<QProgressBar *>(widget))
            if (!progress->maximum() && !progress->minimum()) states << "loading";
        if (auto slider = qobject_cast<QAbstractSlider *>(widget))
            if (slider->isSliderDown()) states << "pressed" << "drag";
        if (selected) states << "selected";
        if ((whole && widget == qApp->focusWidget()) || current) {
            states << "focused";
            focus = id;
        }
        if (states.isEmpty()) states << "normal";
        hit += offset;
        auto box = [offset](QRect rect) {
            return Array{rect.x() + offset.x(), rect.y() + offset.y(), rect.width(), rect.height()};
        };
        objects[id] = Object{{"rect", box(region)}, {"clip", box(visible)}, {"hit", Array{hit.x(), hit.y()}},
                             {"states", Array::fromStringList(states)}, {"type", widget->metaObject()->className()}};
    }

    void item(const QString &id, QAbstractItemView *view, const QModelIndex &index, QStringList states = {})
    {
        const auto rect = view->visualRect(index);
        if (rect.isEmpty()) return;
        add(id, view->viewport(), rect, view->selectionModel()->isSelected(index),
            view->hasFocus() && view->currentIndex() == index, states);
        if (objects.contains(id)) {
            auto entry = objects[id].toObject();
            entry["type"] = view->metaObject()->className();
            // QTableView 的 visualRect 不含网格线。另读整行分配和边界命中，
            // 保留原始单元格框、裁剪与鼠标落点，避免用行步距推断命中范围。
            if (auto table = qobject_cast<QTableView *>(view); table && table->showGrid()
                && table->selectionBehavior() == QAbstractItemView::SelectRows) {
                auto viewport = table->viewport();
                const int row = index.row();
                const int top = table->rowViewportPosition(row);
                const int height = table->rowHeight(row);
                const int x = rect.intersected(viewport->rect()).center().x();
                auto hitRow = [&](int y) {
                    const QPoint point(x, y);
                    return viewport->rect().contains(point) ? table->indexAt(point).row() : -1;
                };
                entry["gridRow"] = Object{
                    {"index", row}, {"top", viewport->mapTo(window, QPoint(x, top)).y()},
                    {"height", height}, {"first", hitRow(top)}, {"last", hitRow(top + height - 1)},
                    {"next", hitRow(top + height)}};
            }
            objects[id] = entry;
        }
    }
};

class Recorder : public QObject {
    QString path, framework, layout;
    QMap<QString, QPointer<QWidget>> widgets;
    QMap<QString, QString> pages;
    QList<std::function<void(Frame &)>> probes;
    Object last;
    int sequence = 0;
    QTimer timer;
    std::optional<QPointF> lastPointer;
public:
    QString page;
    Object values;

    Recorder(QString file, QString implementation, QString arrangement)
        : path(file), framework(implementation), layout(arrangement) {}

    template<class T>
    T *watch(QString id, T *widget, QString owner = {})
    {
        widgets[id] = widget;
        pages[id] = owner;
        return widget;
    }

    void observe(std::function<void(Frame &)> probe) { probes << probe; }

    void start(QWidget *main)
    {
        timer.setSingleShot(true);
        connect(&timer, &QTimer::timeout, this, [this, main] {
            auto window = QApplication::activePopupWidget();
            if (!window) window = QApplication::activeModalWidget();
            if (!window) window = QApplication::activeWindow();
            if (!window) window = main;
            if (!window->isVisible()) return;
            // 工具提示为独立顶层，读取被遮挡的父窗口会得到黑块。
            // 活动状态沿用实际键盘所属窗口，几何和截图取提示窗口本身。
            auto owner = window;
            if (QToolTip::isVisible()) {
                for (auto top : QApplication::topLevelWidgets()) {
                    if (top->isVisible() && top->windowType() == Qt::ToolTip
                            && top->windowHandle() && top->windowHandle()->isExposed()) {
                        window = top;
                        break;
                    }
                }
            }
            if (QToolTip::isVisible() && window == owner) return;
            // 仅在系统整点位置仍对应同一个事件时使用事件的原始精度。
            const auto position = QCursor::pos();
            const bool precise = lastPointer && lastPointer->toPoint() == position;
            Frame frame{window, {}, values, {}, precise ? *lastPointer : QPointF(position)};
            for (auto it = widgets.cbegin(); it != widgets.cend(); ++it)
                if (pages[it.key()].isEmpty() || pages[it.key()] == page)
                    frame.add(it.key(), it.value());
            for (const auto &probe : probes) probe(frame);
            if (frame.objects.isEmpty()) return;
            auto style = qApp->style();
            Object load{{"style", style->objectName()}, {"qtVersion", qVersion()}};
            load["direction"] = window->layoutDirection() == Qt::RightToLeft ? "rtl" : "ltr";
            for (QByteArray name : {"RequestedTheme", "StyleId", "FallbackReason", "DrawingStyle", "DrawingFallbackReason", "ApiVersion"}) {
                auto value = style->property(("themeBridge" + name).constData());
                if (value.isValid())
                    load[QString::fromLatin1(name.left(1).toLower() + name.mid(1))] = QJsonValue::fromVariant(value);
            }
            // Qt 5 映射提示期间可能重建平台窗口，QWidget 的旧编号此时已经失效。
            auto handle = window->windowHandle();
            if (!handle) return;
            Object info{{"title", window->windowTitle().isEmpty() ? main->windowTitle() : window->windowTitle()},
                        {"width", window->width()}, {"height", window->height()},
                        {"scale", window->devicePixelRatioF()},
                        {"xid", QGuiApplication::platformName() == "xcb" ? int(handle->winId()) : 0}};
            if (QGuiApplication::platformName().startsWith("wayland")) {
                const auto m = handle->frameMargins();
                info["frameMargins"] = QJsonArray{m.left(), m.top(), m.right(), m.bottom()};
            }
            Object snapshot{{"version", 1}, {"status", "ready"}, {"framework", framework}, {"layout", layout},
                            {"pid", int(qApp->applicationPid())}, {"load", load}, {"page", page},
                            {"active", owner->isActiveWindow()}, {"window", info}, {"objects", frame.objects},
                            {"focus", frame.focus.isEmpty() ? QJsonValue(QJsonValue::Null) : QJsonValue(frame.focus)},
                            {"values", frame.values}};
            if (snapshot == last) return;
            last = snapshot;
            // 附加读数不单独递增序号，避免仅指针平移被当作控件反馈。
            if (precise) {
                const auto local = frame.cursor - window->mapToGlobal(QPoint());
                snapshot["pointerPosition"] = Array{local.x(), local.y()};
            }
            snapshot["seq"] = ++sequence;
            if (!publish(path, snapshot)) {
                qCritical() << "无法原子写入状态" << path;
                qApp->exit(1);
            }
        });
        qApp->installEventFilter(this);
        timer.start(0);
    }

    bool eventFilter(QObject *, QEvent *event) override
    {
        // Qt 5 在派发 QWidget 事件时会把局部点转为整数，屏幕坐标仍保留小数。
        if (event->spontaneous() && (event->type() == QEvent::MouseMove
                || event->type() == QEvent::MouseButtonPress || event->type() == QEvent::MouseButtonRelease
                || event->type() == QEvent::MouseButtonDblClick)) {
            const auto mouse = static_cast<QMouseEvent *>(event);
#if QT_VERSION_MAJOR >= 6
            lastPointer = mouse->globalPosition();
#else
            lastPointer = mouse->screenPos();
#endif
        }
        // 合并同一轮输入、布局和绘制通知，空闲时不轮询控件。
        switch (event->type()) {
        case QEvent::Paint: case QEvent::Move: case QEvent::Resize: case QEvent::LayoutRequest:
        case QEvent::Expose: case QEvent::WinIdChange: case QEvent::PlatformSurface:
        case QEvent::Show: case QEvent::Hide: case QEvent::Enter: case QEvent::Leave:
        case QEvent::MouseButtonPress: case QEvent::MouseButtonRelease: case QEvent::MouseMove:
        case QEvent::KeyPress: case QEvent::KeyRelease: case QEvent::Wheel:
        case QEvent::FocusIn: case QEvent::FocusOut: case QEvent::WindowActivate: case QEvent::WindowDeactivate:
            if (!timer.isActive()) timer.start(8);
            break;
        default:
            break;
        }
        return false;
    }
};
