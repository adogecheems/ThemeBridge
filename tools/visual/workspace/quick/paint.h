// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <QDeadlineTimer>
#include <QQuickWindow>
#include <memory>
#include <unistd.h>

// 两个信号均在渲染线程直接读取时钟，各窗口的进程号和窗口号在界面线程取得。
static void recordRendering(QQuickWindow *window, int output)
{
    struct Timing {
        qint64 begin = 0;
        qint64 lastWrite = 0;
    };
    const auto timing = std::make_shared<Timing>();
    const auto pid = QCoreApplication::applicationPid();
    const auto xid = qint64(window->winId());
    auto now = [] { return QDeadlineTimer::current(Qt::PreciseTimer).deadlineNSecs(); };
    QObject::connect(window, &QQuickWindow::beforeSynchronizing, window, [=] {
        timing->begin = now();
    }, Qt::DirectConnection);
    QObject::connect(window, &QQuickWindow::afterRendering, window, [=] {
        const auto end = now();
        if (!timing->begin) return;
        const qint64 frame[] = {pid, xid, timing->begin, end, timing->lastWrite};
        if (::write(output, frame, sizeof(frame)) != sizeof(frame)) qFatal("无法保存场景绘制记录");
        timing->begin = 0;
        timing->lastWrite = now() - end;
    }, Qt::DirectConnection);
}
