// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../tools/visual/workspace/widgets/paint.h"
#include <QPaintEvent>

// 在主窗或旁窗的外层事件内发送两次绘制。仅验证分组，不用合成时间判断性能。
class PaintFilter final : public QObject {
public:
    QWidget *child = nullptr;
    bool eventFilter(QObject *, QEvent *event) override
    {
        if (event->type() == QEvent::Paint) return true;
        if (event->type() != QEvent::Resize && event->type() != QEvent::Expose &&
            event->type() != QEvent::UpdateRequest) return false;
        if (child) {
            QPaintEvent paint(child->rect());
            QCoreApplication::sendEvent(child, &paint);
            QCoreApplication::sendEvent(child, &paint);
        }
        return true;
    }
};

int main(int argc, char **argv)
{
    PaintApplication app(argc, argv, qEnvironmentVariableIntValue("THEMEBRIDGE_WORKSPACE_FRAME_FD"));
    QWidget window, other, inside(&window), outside(&other);
    window.winId();
    other.winId();
    PaintFilter filter;
    app.installEventFilter(&filter);
    app.target = &window;
    QResizeEvent change({400, 200}, {390, 200});
    QCoreApplication::sendEvent(window.windowHandle(), &change);
    filter.child = &outside;
    QCoreApplication::sendEvent(window.windowHandle(), &change);
    filter.child = &inside;
    QCoreApplication::sendEvent(other.windowHandle(), &change);
    QCoreApplication::sendEvent(window.windowHandle(), &change);
    QExposeEvent expose(window.rect());
    QCoreApplication::sendEvent(window.windowHandle(), &expose);
    QEvent update(QEvent::UpdateRequest);
    QCoreApplication::sendEvent(&window, &update);
    app.target = nullptr;
    return 0;
}
