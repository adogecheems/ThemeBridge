// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <QApplication>
#include <QDeadlineTimer>
#include <QWidget>
#include <QWindow>
#include <unistd.h>

// 只在性能采集的预热进程中使用。一次更新中即使许多子控件都绘制，也只记一帧。
class PaintApplication final : public QApplication {
    int output;
    bool updating = false;
    bool painted = false;
    qint64 lastWrite = 0;

    static qint64 now() { return QDeadlineTimer::current(Qt::PreciseTimer).deadlineNSecs(); }

public:
    QWidget *target = nullptr;

    PaintApplication(int &argc, char **argv, int fd) : QApplication(argc, argv), output(fd) {}

    bool notify(QObject *receiver, QEvent *event) override
    {
        if (updating && event->type() == QEvent::Paint) {
            auto widget = qobject_cast<QWidget *>(receiver);
            if (widget && widget->window() == target) painted = true;
        }
        if (updating || !target ||
            !((event->type() == QEvent::UpdateRequest && receiver == target) ||
              (event->type() == QEvent::Expose && receiver == target->windowHandle())))
            return QApplication::notify(receiver, event);

        updating = true;
        painted = false;
        const auto begin = now();
        const bool handled = QApplication::notify(receiver, event);
        const auto end = now();
        updating = false;
        if (painted) {
            const qint64 frame[] = {applicationPid(), qint64(target->winId()), begin, end, lastWrite};
            if (::write(output, frame, sizeof(frame)) != sizeof(frame)) qFatal("无法保存控件重绘记录");
            lastWrite = now() - end;
        }
        return handled;
    }
};
