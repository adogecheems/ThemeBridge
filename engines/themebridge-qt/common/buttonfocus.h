// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QGuiApplication>
#include <QPointer>
#include <QTimer>
#include <QWindow>

// GTK 4 的焦点提示从键盘导航开始计时。点击只转移提示，不延长时限。
// 只记当前窗口，不修改应用的输入焦点和键盘导航状态。
class ButtonFocus final : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QWindow *window READ window NOTIFY windowChanged)
    QPointer<QWindow> recent;
    QTimer timeout;
public:
    ButtonFocus()
    {
        timeout.setSingleShot(true);
        connect(&timeout, &QTimer::timeout, this, [this] { navigate(nullptr); });
        connect(qGuiApp, &QGuiApplication::focusWindowChanged, this, [this](QWindow *active) {
            if (active != recent) navigate(nullptr);
        });
    }

    QWindow *window() const { return recent; }

    Q_INVOKABLE void navigate(QWindow *target)
    {
        if (target)
            timeout.start(3000);
        else
            timeout.stop();
        if (recent == target) return;
        recent = target;
        emit windowChanged();
    }

signals:
    void windowChanged();
};
