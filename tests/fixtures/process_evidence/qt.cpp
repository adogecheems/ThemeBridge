// SPDX-License-Identifier: GPL-3.0-or-later
// 隔离测试进程。关闭窗口后保留托盘对象，只有测试管道关闭时才退出。
#include <QApplication>
#include <QDBusConnection>
#include <QPushButton>
#include <QSocketNotifier>
#include <QStyle>
#include <QSystemTrayIcon>
#include <QTimer>
#include <cstdio>
#include <sys/prctl.h>

int main(int argc, char **argv)
{
    QApplication app(argc, argv);
    app.setQuitOnLastWindowClosed(false);
    auto bus = QDBusConnection::sessionBus();
    const QString name = QStringLiteral("org.example.ThemeBridgeFixture");
    if (!bus.registerService(name))
        return 2;
    QPushButton button(QStringLiteral("测试窗口"));
    QSystemTrayIcon tray(button.style()->standardIcon(QStyle::SP_FileIcon));
    tray.show();
    button.show();
    auto state = [&] {
        std::printf("%s %d %d\n", qPrintable(button.style()->objectName()), button.isVisible(), tray.isVisible());
        std::fflush(stdout);
    };
    QSocketNotifier input(fileno(stdin), QSocketNotifier::Read);
    QObject::connect(&input, &QSocketNotifier::activated, [&] {
        char command[64];
        if (!std::fgets(command, sizeof(command), stdin)) {
            app.quit();
            return;
        }
        const QByteArray key = QByteArray(command).trimmed();
        if (key == "close")
            button.close();
        else if (key == "open")
            button.show();
        else if (key == "fallback")
            app.setStyle(QStringLiteral("Fusion"));
        else if (key == "rebind") {
            bus.unregisterService(name);
            bus = QDBusConnection::connectToBus(QDBusConnection::SessionBus, QStringLiteral("new"));
            if (!bus.registerService(name))
                app.exit(3);
        } else if (key == "release")
            bus.unregisterService(name);
        else if (key == "private")
            prctl(PR_SET_DUMPABLE, 0);
        QTimer::singleShot(10, state);
    });
    QTimer::singleShot(10, state);
    return app.exec();
}
