// SPDX-License-Identifier: GPL-3.0-or-later
// 宿主负责原子发布实测快照。样例没有设置状态、模拟点击或读取预期的通道。
#include <QGuiApplication>
#include <QInputEvent>
#include <atomic>
#include <functional>
#include <memory>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QQmlApplicationEngine>
#include <QQmlContext>
#include <QPointer>
#include <QQuickItem>
#include <QQuickStyle>
#include <QQuickWindow>
#include <QSaveFile>
#include <QStandardItemModel>
#include <QTemporaryDir>
#include <QTimer>
#include "paint.h"

// 高负载时不能只靠下一次轮询观察短暂的按住状态。事件由 Qt 正常分发后立即读取。
class Application : public QGuiApplication
{
public:
    using QGuiApplication::QGuiApplication;
    std::function<void(QQuickWindow *)> observed;
    bool notify(QObject *receiver, QEvent *event) override
    {
        const bool input = event->isInputEvent() && receiver->isWindowType()
            && (event->type() == QEvent::MouseButtonPress || event->type() == QEvent::MouseButtonRelease
                || event->type() == QEvent::KeyPress || event->type() == QEvent::KeyRelease);
        QPointer<QQuickWindow> released;
        if (input && event->type() == QEvent::MouseButtonRelease)
            released = qobject_cast<QQuickWindow *>(receiver);
        const bool result = QGuiApplication::notify(receiver, event);
        if (input && observed)
            observed(released);
        return result;
    }
};

// 输入返回时新控件可能已经可见，布局却还没执行。先等这个窗口下一次同步，
// 再识别对应的交换，避免把输入前已在渲染线程中的旧帧算进来。
static auto nextFrame(QQuickWindow *window)
{
    auto swapped = std::make_shared<std::atomic_bool>(false);
    constexpr auto once = Qt::ConnectionType(Qt::DirectConnection | Qt::SingleShotConnection);
    QObject::connect(window, &QQuickWindow::beforeSynchronizing, window, [window, swapped] {
        QObject::connect(window, &QQuickWindow::frameSwapped, window, [swapped] {
            swapped->store(true);
        }, once);
    }, once);
    return swapped;
}

static QJsonArray rect(const QRectF &r)
{
    return {r.x(), r.y(), r.width(), r.height()};
}

static QRectF frame(QQuickItem *item)
{
    return item->mapRectToScene(QRectF(0, 0, item->width(), item->height()));
}

// 同一原生窗口内，菜单项与被覆盖的页面按钮可能处在相同的坐标。
// null 表示页面层，无法辨认的弹层不提供层级证据。
static QJsonValue popupOwner(QQuickItem *item)
{
    QString owner;
    for (auto p = item->parentItem(); p; p = p->parentItem()) {
        if (p->inherits("QQuickPopupItem"))
            return owner.isEmpty() ? QJsonValue(QJsonValue::Undefined) : QJsonValue(owner);
        if (p->objectName().startsWith("tb:"))
            owner = p->objectName().mid(3);
    }
    return QJsonValue(QJsonValue::Null);
}

static void labelBoxes(QQuickItem *item, QJsonObject &entry)
{
    for (auto child : item->childItems()) {
        if (!child->isVisible() || child->opacity() == 0 || child->objectName().startsWith("tb:"))
            continue;
        if (!frame(child).isEmpty()) {
            if (child->inherits("QQuickImage"))
                entry["icon"] = rect(frame(child));
            const bool painted = child->inherits("QQuickPaintedItem")
                && child->property("themeBridgePaintedText").toBool()
                && !child->property("text").toString().isEmpty();
            if (child->inherits("QQuickText") || painted) {
                entry["text"] = rect(frame(child));
                const auto offset = child->baselineOffset();
                if (offset > 0 && offset <= child->height()) {
                    entry["baseline"] = child->mapToScene({0, offset}).y();
                    entry["baselineSource"] = painted ? "paintedText" : "quickText";
                }
            }
        }
        labelBoxes(child, entry);
    }
}

struct Snapshot {
    QJsonObject objects;
    QJsonValue focus = QJsonValue::Null;
    QQuickItem *focused;
    QString dialog;
    bool active;
    QJsonObject pageLinks{};
    QJsonObject chooserParts{};
    QQuickItem *places = nullptr;
    QQuickItem *actions = nullptr;

    // 只读 QtQuick.Dialogs 已创建的侧栏、目录代理和原生按钮组。
    void observeChooser(QQuickItem *item, const QRectF &box, const QRectF &visible)
    {
        if (visible.isEmpty()) return;
        auto part = [&] {
            return QJsonObject{{"rect", rect(box)}, {"clip", rect(visible)},
                               {"type", item->metaObject()->className()}};
        };
        if (item->inherits("QQuickSideBar")) {
            places = item;
            chooserParts["sidebar"] = part();
        } else if (item->inherits("QQuickDialogButtonBox")) {
            actions = item;
            chooserParts["buttons"] = part();
        } else if (item->inherits("QQuickAbstractButton")) {
            if (places && places->isAncestorOf(item) && item->property("folderName").isValid()
                    && item->property("index").isValid() && item->property("index").toInt() == 0) {
                auto row = part();
                labelBoxes(item, row);
                chooserParts["firstRow"] = row;
            }
            if (actions && actions->isAncestorOf(item)) {
                auto group = chooserParts["buttons"].toObject();
                auto buttons = group["actions"].toArray();
                buttons.append(rect(box));
                group["actions"] = buttons;
                chooserParts["buttons"] = group;
            }
        }
    }

    void collect(QQuickItem *item, QRectF clip)
    {
        if (!item->isVisible() || item->opacity() == 0)
            return;
        auto box = frame(item);
        auto visible = box.intersected(clip);
        if (dialog == "chooser") observeChooser(item, box, visible);
        auto name = item->objectName();
        if (name.startsWith("pageLink:") && !visible.isEmpty())
            pageLinks[name.mid(9)] = rect(visible);
        name = name.startsWith("tb:") ? name.mid(3) : QString();
        // QtQuick.Dialogs 的非原生对话框在窗口的 Overlay 中，读取真正的按钮。
        if (!dialog.isEmpty() && (item->inherits("QQuickPopupItem") || !item->parentItem()))
            name = dialog;
        if (dialog == "chooser" && item->inherits("QQuickAbstractButton")) {
            auto text = item->property("text").toString().remove('&');
            if (text == QCoreApplication::translate("QPlatformTheme", "Cancel") ||
                text == "Cancel" || text == "取消")
                name = "chooserCancel";
        }
        if (item->parentItem() && item->parentItem()->objectName() == "transferSplit"
                && item->containmentMask())
            name = "splitter";
        if (!name.isEmpty() && !box.isEmpty() && !visible.isEmpty()) {
            QJsonArray states;
            if (!active) states.append("inactive");
            if (!item->isEnabled()) states.append("disabled");
            if (item->property("readOnly").toBool()) states.append("readonly");
            if (item->property("running").toBool()) states.append("loading");
            if (item->property("checkState").toInt() == Qt::PartiallyChecked)
                states.append("partial");
            else if (item->property("checked").toBool() || item->property("rowSelected").toBool())
                states.append("selected");
            if (item->property("hovered").toBool() || item->property("containsMouse").toBool())
                states.append("hover");
            if (item->property("pressed").toBool()) states.append("pressed");
            if (!item->property("selectedText").toString().isEmpty()) states.append("selection");
            if (focused && (item == focused || item->isAncestorOf(focused))) {
                focus = name;
                states.append("focused");
            }
            if (states.isEmpty()) states.append("normal");
            auto hit = visible.center();
            QJsonObject entry{{"rect", rect(box)}, {"clip", rect(visible)},
                              {"hit", QJsonArray{hit.x(), hit.y()}}, {"states", states}};
            if (item->inherits("QQuickAbstractButton")) {
                entry["popupOwner"] = popupOwner(item);
                labelBoxes(item, entry);
            }
            objects[name] = entry;
        }
        if (item->clip()) {
            if (visible.isEmpty()) return;
            clip = visible;
        }
        for (auto child : item->childItems())
            collect(child, clip);
    }
};

static QJsonObject object(QObject *obj, const char *property)
{
    return QJsonDocument::fromJson(obj->property(property).toByteArray()).object();
}

int main(int argc, char **argv)
{
    if (argc != 7) return 2;
    const QString dir = argv[1], framework = argv[2], layout = argv[3], page = argv[4];
    QFile file(argv[5]);
    const QString statePath = argv[6];
    int seq = 0;
    auto publish = [&](QJsonObject state) {
        state["version"] = 1;
        state["seq"] = ++seq;
        QSaveFile out(statePath);
        auto json = QJsonDocument(state).toJson(QJsonDocument::Compact);
        return out.open(QIODevice::WriteOnly) && out.write(json) == json.size() && out.commit();
    };
    auto error = [&](const QString &message) {
        qCritical().noquote() << message;
        publish({{"status", "error"}, {"code", "quick"}, {"message", message}});
        return 1;
    };
    Application app(argc, argv);
    if (qEnvironmentVariableIntValue("THEMEBRIDGE_WORKSPACE_RTL") == 1)
        QGuiApplication::setLayoutDirection(Qt::RightToLeft);
    QGuiApplication::setApplicationDisplayName("传输与设备管理中心");
    if (!file.open(QIODevice::ReadOnly)) return error(file.errorString());
    auto data = QJsonDocument::fromJson(file.readAll()).object();
    QTemporaryDir samples;
    if (!samples.isValid()) return error(samples.errorString());
    for (auto entry : data["files"].toArray()) {
        auto record = entry.toObject();
        QString name = QFileInfo(record["name"].toString()).fileName();
        if (name == "." || name == ".." || name.isEmpty()) return error("样本名称无效");
        if (record["kind"] == "folder" || record["kind"] == "locked") {
            QDir(samples.path()).mkdir(name);
        } else {
            QFile sample(samples.filePath(name));
            if (!sample.open(QIODevice::WriteOnly)) return error(sample.errorString());
            sample.write(data["editor"].toObject()["text"].toString().toUtf8());
        }
    }
    // 保留样本中图片的原始颜色，由 Image 控件缩放。
    auto rows = data["editor"].toObject()["image"].toArray();
    QImage image(rows.first().toArray().size(), rows.size(), QImage::Format_RGB32);
    for (int y = 0; y < image.height(); ++y)
        for (int x = 0; x < image.width(); ++x)
            image.setPixelColor(x, y, QColor(rows[y].toArray().at(x).toString()));
    if (!image.save(samples.filePath("preview.png"))) return error("无法准备图像");

    QStandardItemModel categories;
    categories.setItemRoleNames({{Qt::DisplayRole, "display"}, {Qt::UserRole, "key"}});
    QStandardItem *all = nullptr;
    for (auto category : data["categories"].toArray()) {
        auto item = new QStandardItem(category.toObject()["name"].toString());
        item->setData(category.toObject()["id"].toString(), Qt::UserRole);
        if (!all) { categories.appendRow(item); all = item; }
        else all->appendRow(item);
    }
    // 文件页的树负责目录层次。勾选和文件移动使用该页自己的记录。
    QStandardItemModel directories;
    directories.setItemRoleNames(categories.roleNames());
    auto home = new QStandardItem("主目录");
    home->setData("home", Qt::UserRole);
    directories.appendRow(home);
    QHash<QString, QStandardItem *> parents{{"home", home}};
    auto appendDirectories = [&](auto &&visit, const QString &parent) -> void {
        for (const auto &entry : data["files"].toArray()) {
            const auto record = entry.toObject();
            if (record["parent"] != parent ||
                (record["kind"] != "folder" && record["kind"] != "locked")) continue;
            const auto key = record["id"].toString();
            if (parents.contains(key)) continue;
            auto directory = new QStandardItem(record["name"].toString());
            directory->setData(key, Qt::UserRole);
            parents[parent]->appendRow(directory);
            parents.insert(key, directory);
            visit(visit, key);
        }
    };
    appendDirectories(appendDirectories, "home");
    QQmlApplicationEngine engine;
    auto context = engine.rootContext();
    context->setContextProperty("categoryModel", &categories);
    context->setContextProperty("directoryModel", &directories);
    context->setContextProperty("workspaceData", data.toVariantMap());
    context->setContextProperty("workspaceInitialPage", page);
    context->setContextProperty("workspaceClassic", layout == "classic");
    context->setContextProperty("workspaceKirigami", framework == "kirigami");
    context->setContextProperty("workspaceFiles", QUrl::fromLocalFile(samples.path() + "/"));
    engine.load(QUrl::fromLocalFile(dir + (framework == "kirigami" ? "/KShell.qml" : "/QuickShell.qml")));
    if (engine.rootObjects().isEmpty()) return error("无法启动 QML 工作区，请核对导入路径和插件");
    auto main = qobject_cast<QQuickWindow *>(engine.rootObjects().first());
    auto workspace = main ? main->findChild<QQuickItem *>("workspace") : nullptr;
    if (!workspace) return error("找不到工作区");
    const int fd = qEnvironmentVariableIntValue("THEMEBRIDGE_WORKSPACE_FRAME_FD");
    if (fd >= 3) {
        recordRendering(main, fd);
        // 在对话框真正显示时才读取窗口号，避免为了计时提前创建原生窗口。
        for (auto window : QGuiApplication::allWindows()) {
            auto settings = qobject_cast<QQuickWindow *>(window);
            if (!settings || settings->objectName() != "settingsWindow") continue;
            QObject::connect(settings, &QWindow::visibleChanged, settings, [settings, fd](bool visible) {
                if (visible) recordRendering(settings, fd);
            }, Qt::SingleShotConnection);
        }
    }
    QTimer timer;
    QJsonObject previous;
    QPointer<QQuickWindow> pendingWindow;
    std::shared_ptr<std::atomic_bool> swapped;
    auto sample = [&](QQuickWindow *released) {
        auto window = main;
        for (auto other : QGuiApplication::topLevelWindows()) {
            if (other->isVisible() && other->objectName() == "settingsWindow")
                window = qobject_cast<QQuickWindow *>(other);
        }
        auto dialog = workspace->property("dialog").toString();
        if (!dialog.isEmpty()) {
            for (auto other : QGuiApplication::topLevelWindows()) {
                if (other->isVisible() && other->transientParent() == window &&
                    qobject_cast<QQuickWindow *>(other)) {
                    window = qobject_cast<QQuickWindow *>(other);
                    break;
                }
            }
        }
        if (!window || !window->isExposed()) return;
        Snapshot snapshot{{}, QJsonValue::Null, window->activeFocusItem(),
                          dialog, window->isActive()};
        snapshot.collect(window->contentItem(), QRectF(QPointF(), window->size()));
        if (snapshot.objects.isEmpty()) return;
        auto load = object(main, "loadJson");
        load["style"] = QQuickStyle::name();
        load["qtVersion"] = QString::fromLatin1(qVersion());
        auto origin = window->mapToGlobal(QPoint(0, 0));
        QJsonObject state {
            {"pid", QCoreApplication::applicationPid()},
            {"status", "ready"}, {"framework", framework}, {"layout", layout},
            {"page", workspace->property("page").toString()},
            {"window", QJsonObject{{"title", window->title().isEmpty() ? main->title() : window->title()}, {"width", window->width()},
                {"height", window->height()}, {"xid", QGuiApplication::platformName() == "xcb" ? qint64(window->winId()) : 0},
                {"x", origin.x()}, {"y", origin.y()}, {"scale", window->devicePixelRatio()}}},
            {"load", load}, {"objects", snapshot.objects}, {"active", window->isActive()},
            {"focus", snapshot.focus}, {"values", object(workspace, "valuesJson")}
        };
        if (QGuiApplication::platformName().startsWith("wayland")) {
            auto info = state["window"].toObject();
            const auto m = window->frameMargins();
            info["frameMargins"] = QJsonArray{m.left(), m.top(), m.right(), m.bottom()};
            state["window"] = info;
        }
        if (!snapshot.pageLinks.isEmpty()) {
            auto values = state["values"].toObject();
            values["pageLinks"] = snapshot.pageLinks;
            state["values"] = values;
        }
        if (snapshot.objects.contains("chooser") && dialog == "chooser") {
            auto values = state["values"].toObject();
            values["chooserParts"] = snapshot.chooserParts;
            state["values"] = values;
        }
        // 只跟踪同窗松开鼠标时控件的增减。弹窗切换不沿用原窗口的交换信号。
        if (pendingWindow != window)
            swapped.reset();
        if (released == window && previous["window"] == state["window"]
                && previous["objects"].toObject().keys() != snapshot.objects.keys()) {
            pendingWindow = window;
            swapped = nextFrame(window);
        }
        if (swapped && !swapped->load())
            state["layoutPending"] = true;
        if (previous == state) return;
        previous = state;
        if (!publish(state)) app.exit(error("写入状态失败"));
    };
    QObject::connect(&timer, &QTimer::timeout, [&] { sample(nullptr); });
    QObject::connect(main, &QQuickWindow::frameSwapped, &timer, [&] {
        if (!timer.isActive()) {
            app.observed = sample;
            timer.start(16);
        }
    }, Qt::QueuedConnection);
    main->requestActivate();
    const auto result = app.exec();
    app.observed = {};
    return result;
}
