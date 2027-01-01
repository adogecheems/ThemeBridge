// SPDX-License-Identifier: GPL-3.0-or-later
#include "workspace.h"
#include "paint.h"
#include <memory>
#include "transfers.h"
#include "settings.h"
#include "files.h"
#include "devices.h"
#include "editor.h"
#include "controls.h"

int main(int argc, char **argv)
{
    const int fd = qEnvironmentVariableIntValue("THEMEBRIDGE_WORKSPACE_FRAME_FD");
    std::unique_ptr<QApplication> process;
    if (fd >= 3) process = std::make_unique<PaintApplication>(argc, argv, fd);
    else process = std::make_unique<QApplication>(argc, argv);
    auto &app = *process;
    if (qEnvironmentVariableIntValue("THEMEBRIDGE_WORKSPACE_RTL") == 1)
        app.setLayoutDirection(Qt::RightToLeft);
    QCommandLineParser parser;
    for (const auto &key : {"framework", "layout", "page", "state", "data"})
        parser.addOption(QCommandLineOption(key, {}, key));
    const bool valid = parser.parse(app.arguments());
    const auto path = parser.value("state");
    if (QFileInfo(path) == QFileInfo(parser.value("data"))) {
        qCritical() << "状态和输入必须使用不同文件";
        return 2;
    }
    auto fail = [path](QString code, QString message) {
        qCritical().noquote() << message;
        if (!path.isEmpty())
            publish(path, {{"version", 1}, {"status", "error"}, {"seq", 1}, {"code", code}, {"message", message}});
        return 2;
    };
    const QString framework = QString("qt%1").arg(QT_VERSION_MAJOR);
    const QString layout = parser.value("layout"), page = parser.value("page");
    const QStringList pages{"transfers", "files", "devices", "preferences", "editor", "controls"};
    if (!valid || !parser.positionalArguments().isEmpty() || path.isEmpty() || parser.value("data").isEmpty()
        || framework != parser.value("framework") || (layout != "modern" && layout != "classic")
        || !pages.contains(page))
        return fail("invalid-arguments", "启动参数无效，需要指定对应的框架、布局、页面、数据和状态文件");
    QFile file(parser.value("data"));
    if (!file.open(QIODevice::ReadOnly)) return fail("invalid-data", "无法读取样例数据");
    Object data = QJsonDocument::fromJson(file.readAll()).object();
    QStringList ids;
    for (auto item : data["pages"].toArray()) ids << item.toObject()["id"].toString();
    if (data["version"].toInt() != 1 || ids != pages || data["window"].toObject()["wide"].toArray().size() != 2
        || data["navigation"].toArray().size() != 2 || data["categories"].toArray().isEmpty()
        || data["transfers"].toArray().isEmpty() || data["devices"].toArray().isEmpty())
        return fail("invalid-data", "仅支持版本 1 的完整工作区数据");
    Workspace window(data, framework, layout, path);
    auto timed = fd >= 3 ? static_cast<PaintApplication *>(process.get()) : nullptr;
    if (timed) timed->target = &window;
    window.start(page);
    const int result = app.exec();
    if (timed) timed->target = nullptr;
    return result;
}
