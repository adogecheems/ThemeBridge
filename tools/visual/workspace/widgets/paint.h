// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <QApplication>
#include <QDeadlineTimer>
#include <QDialog>
#include <QPointer>
#include <QWidget>
#include <QWindow>
#include <unistd.h>

// 只在性能采集的预热进程中使用。一次更新中即使许多子控件都绘制，也只记一帧。
class PaintApplication final : public QApplication {
    int output;
    QPointer<QWidget> dialog;
    QWidget *updating = nullptr;
    bool painted = false;
    qint64 mainWrite = 0, dialogWrite = 0;

    static qint64 now() { return QDeadlineTimer::current(Qt::PreciseTimer).deadlineNSecs(); }

public:
    QWidget *target = nullptr;

    PaintApplication(int &argc, char **argv, int fd) : QApplication(argc, argv), output(fd) {}

    bool notify(QObject *receiver, QEvent *event) override
    {
        if (updating && event->type() == QEvent::Paint) {
            auto widget = qobject_cast<QWidget *>(receiver);
            if (widget && widget->window() == updating) painted = true;
        }
        if (updating || !target) return QApplication::notify(receiver, event);
        if (event->type() == QEvent::Show) {
            auto shown = qobject_cast<QDialog *>(receiver);
            if (shown && shown->parentWidget() == target && shown->isModal()) dialog = shown;
        }
        // Qt 可在原生窗口尺寸变化时直接绘制整棵控件树，不再派发单独的更新请求。
        auto matches = [&](QWidget *w) {
            return w && ((event->type() == QEvent::UpdateRequest && receiver == w) ||
                         ((event->type() == QEvent::Expose || event->type() == QEvent::Resize) &&
                          receiver == w->windowHandle()));
        };
        auto window = matches(target) ? target : matches(dialog) ? dialog.data() : nullptr;
        if (!window) return QApplication::notify(receiver, event);

        updating = window;
        painted = false;
        const auto begin = now();
        const bool handled = QApplication::notify(receiver, event);
        const auto end = now();
        updating = nullptr;
        if (painted && (window == target || window == dialog)) {
            auto &lastWrite = window == target ? mainWrite : dialogWrite;
            const qint64 frame[] = {applicationPid(), qint64(window->winId()), begin, end, lastWrite};
            if (::write(output, frame, sizeof(frame)) != sizeof(frame)) qFatal("无法保存控件重绘记录");
            lastWrite = now() - end;
        }
        return handled;
    }
};
