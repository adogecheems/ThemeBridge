// SPDX-License-Identifier: GPL-3.0-or-later
// 在离屏窗口向真实控件发送事件，截取控件或分栏整窗。
#include <cstdio>
#include <stdexcept>
#include <functional>
#include <QApplication>
#include <QCheckBox>
#include <QDir>
#include <QElapsedTimer>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLineEdit>
#include <QListWidget>
#include <QFontInfo>
#include <QStyleOptionViewItem>
#include <QTextLayout>
#include <QGlyphRun>
#include <QPushButton>
#include <QSlider>
#include <QStyle>
#include <QTest>
#if QT_VERSION_MAJOR >= 6
#include <QQmlApplicationEngine>
#include <QQuickWindow>
#include <QQuickItem>
#include <QQuickStyle>
#endif

#include "qt_layers.h"

static const int layers = qEnvironmentVariableIntValue("TB_VISUAL_LAYERS");
static const QStringList names{"button", "suggested", "slider", "switch", "entry", "selected", "toggle"};
static constexpr int focusCount = 4;
static constexpr int width = 256, height = 72;
static QJsonObject geometry;
static QJsonObject typeMetrics;

// 使用控件最终继承的字体，另取真实字串的后备字形。只查主字体会漏掉汉字回退。
static QJsonObject fontEvidence(const QFont &font, const QString &text)
{
    const QFontInfo resolved(font);
    const QFontMetricsF metrics(font);
    QTextLayout layout(text, font);
    layout.beginLayout();
    auto line = layout.createLine();
    line.setLineWidth(10000);
    layout.endLayout();
    QJsonArray glyphs;
    for (const auto &run : layout.glyphRuns()) {
        const auto raw = run.rawFont();
        glyphs.append(QJsonObject{{"family", raw.familyName()}, {"style", raw.styleName()},
                                  {"weight", int(raw.weight())}, {"pixels", raw.pixelSize()}});
    }
    return {{"requested", font.family()}, {"resolved", resolved.family()}, {"points", font.pointSizeF()},
            {"weight", int(font.weight())}, {"dpi", metrics.fontDpi()}, {"ascent", line.ascent()},
            {"height", line.height()}, {"advance", line.horizontalAdvance()}, {"glyphs", glyphs}};
}
static const bool search = qEnvironmentVariableIsSet("TB_VISUAL_SEARCH");

static void require(bool ok, const QString &message)
{
    // 先销毁 QML 引擎和窗口，带渲染线程时直接 exit 可能挂起。
    if (!ok)
        throw std::runtime_error(message.toStdString());
}

static void report(QObject *plugin, bool quick, const QJsonObject &platform = {})
{
    require(plugin, "Qt 主题插件未加载");
    const auto requested = plugin->property(quick ? "requestedTheme" : "themeBridgeRequestedTheme");
    const auto actual = plugin->property(quick ? "styleId" : "themeBridgeStyleId");
    const auto reason = plugin->property(quick ? "fallbackReason" : "themeBridgeFallbackReason");
    require(requested.isValid() && actual.isValid() && reason.isValid(), "Qt 插件未提供诊断信息");
    const bool contrast = quick ? plugin->property("highContrast").toBool() : reason == "high-contrast";
    QJsonObject result{{"requestedTheme", requested.toString()}, {"styleId", actual.toString()},
                       {"fallbackReason", reason.toString()}, {"highContrast", contrast},
                       {"geometry", geometry}};
    if (!platform.isEmpty())
        result.insert("kirigami", platform);
    if (!typeMetrics.isEmpty())
        result.insert("rowFont", typeMetrics);
    // TB-40 之前无此属性，保留新版插件提供的空字符串。
    const auto field = plugin->property(quick ? "validationField" : "themeBridgeValidationField");
    if (field.isValid())
        result.insert("validationField", field.toString());
    if (search) {
        for (QByteArray key : {"apiVersion", "requestedDrawingStyle", "drawingStyle", "drawingFallbackReason"}) {
            const auto name = "themeBridge" + key.left(1).toUpper() + key.mid(1);
            const auto value = plugin->property(quick ? key.constData() : name.constData());
            require(value.isValid(), "缺少绘制诊断 " + QString::fromLatin1(key));
            result.insert(QString::fromLatin1(key), QJsonValue::fromVariant(value));
        }
    }
    std::puts(QJsonDocument(result).toJson(QJsonDocument::Compact).constData());
}

static void captureLayers(QWindow *window, const QDir &out, const std::function<QImage()> &grab,
                          const std::function<void()> &selectSecond)
{
    require(QTest::qWaitForWindowActive(window), "Qt 分栏窗口未激活");
    QTest::mouseMove(window, {1, 1});
    for (const QString &file : {QStringLiteral("layers.png"), QStringLiteral("changed.png")}) {
        if (file == "changed.png") selectSecond();
        QCoreApplication::processEvents();
        const auto image = grab();
        require(image.size() == QSize(layers, 320) * window->devicePixelRatio(), "分栏窗口尺寸异常");
        require(image.save(out.filePath(file)), "保存分栏窗口失败");
    }
}

static void capture(QWindow *window, const QList<QObject *> &controls,
                    const QDir &out, const std::function<QImage()> &grab)
{
    require(QTest::qWaitForWindowActive(window), "Qt 离屏窗口未激活");
    const auto scale = window->devicePixelRatio();
    auto save = [&](int row, const QString &state) {
        QCoreApplication::processEvents();
        const auto name = names[row] + "-" + state;
        const auto image = grab();
        require(image.size() == window->size() * scale, name + " 截图尺寸异常");
        const auto cell = image.copy(0, row * height * scale, width * scale, height * scale);
        require(cell.save(out.filePath(name + ".png")), name + " 保存失败");
    };

    QTest::mouseMove(window, {1, 1});
    if (search) {
        QCoreApplication::processEvents();
        require(grab().save(out.filePath("search-normal.png")), "保存搜索框失败");
        return;
    }
    for (int i = 0; i < controls.size(); ++i) {
        auto *control = controls[i];
        geometry.insert(names[i], QJsonArray{control->property("width").toDouble(),
                                             control->property("height").toDouble()});
    }
    if (qEnvironmentVariableIsSet("TB_VISUAL_TRANSITIONS")) {
        for (int i : {0, 3}) {
            save(i, "before");
            auto *widget = qobject_cast<QWidget *>(controls[i]);
            QElapsedTimer clock;
            clock.start();
            if (!i)
                QTest::mouseMove(window, {width/2, height/2});
            else
                controls[i]->setProperty("checked", false);
            QCoreApplication::processEvents();
            const bool changed = i ? !controls[i]->property("checked").toBool()
                : widget ? widget->underMouse() : controls[i]->property("hovered").toBool();
            require(changed, names[i] + " 触发输入失败");
            constexpr struct { const char *name; int ms; } phases[] = {
                {"first", 0}, {"middle", 160}, {"late", 390}, {"end", 1050}
            };
            for (const auto &frame : phases) {
                if (clock.elapsed() < frame.ms)
                    QTest::qWait(frame.ms - clock.elapsed());
                save(i, QString::fromLatin1(frame.name) + '-' + QString::number(clock.elapsed()));
            }
        }
        return;
    }
    if (qEnvironmentVariableIsSet("TB_VISUAL_NORMAL_ONLY")) {
        for (int i = 0; i < controls.size(); ++i)
            save(i, "normal");
        return;
    }
    const bool rowOnly = qEnvironmentVariableIsSet("TB_VISUAL_ROWS");
    // 先取三种扩展控件，点击开关后再按原顺序检查四个控件的键盘焦点。
    for (int n = 0; n < controls.size(); ++n) {
        const int i = (n + focusCount) % controls.size();
        if (rowOnly && names[i] != "selected") continue;
        auto *control = controls[i];
        auto *widget = qobject_cast<QWidget *>(control);
        const QPoint center(width / 2, i * height + height / 2);
        save(i, "normal");
        QTest::mouseMove(window, center);
        auto hovering = [=] { return widget ? widget->underMouse() : control->property("hovered").toBool(); };
        require(QTest::qWaitFor(hovering, 1000), names[i] + " 未悬停");
        save(i, "hover");
        QTest::mousePress(window, Qt::LeftButton, {}, center);
        const auto pressed = !widget ? "pressed" : (qobject_cast<QSlider *>(widget) ? "sliderDown" : "down");
        const bool mouseDown = QGuiApplication::mouseButtons().testFlag(Qt::LeftButton);
        require(i >= focusCount ? mouseDown : control->property(pressed).toBool(), names[i] + " 未按下");
        save(i, "pressed");
        QTest::mouseRelease(window, Qt::LeftButton, {}, center);
        QTest::mouseMove(window, {1, 1});
        require(QTest::qWaitFor([&] { return !hovering(); }, 1000), names[i] + " 悬停未结束");
        if (names[i] == "switch") {
            require(!control->property("checked").toBool(), "开关未关闭");
            save(i, "off");
            control->setProperty("checked", true);
        }
    }
    if (rowOnly) {
        const int i = names.indexOf("selected");
        auto widget = qobject_cast<QWidget *>(controls[i]);
        QTest::mouseMove(window, {1, 1});
        for (int attempt = 0; attempt < 12; ++attempt) {
            QTest::keyClick(window, Qt::Key_Tab);
            QCoreApplication::processEvents();
            if (widget ? widget->hasFocus() : controls[i]->property("visualFocus").toBool()) {
                save(i, "focus");
                return;
            }
        }
        require(false, "Tab 未使选中行获得键盘焦点");
    }
    // 开关之后有多个扩展控件，先用 Tab 回到普通按钮，再逐个核对原有焦点顺序。
    for (int i = 0; i < focusCount; ++i) {
        auto *widget = qobject_cast<QWidget *>(controls[i]);
        auto focused = [&] { return widget ? widget->hasFocus() : controls[i]->property("visualFocus").toBool(); };
        for (int attempt = 0; attempt < (i == 0 ? 8 : 1) && !focused(); ++attempt)
            QTest::keyClick(window, Qt::Key_Tab);
        require(focused(), names[i] + " 未获得键盘焦点");
        save(i, "focus");
    }
    for (auto *control : controls)
        control->setProperty("enabled", false);
    for (int i = 0; i < focusCount; ++i)
        save(i, "disabled");
}

int main(int argc, char **argv) try
{
    require(argc == 3 && qgetenv("QT_QPA_PLATFORM") == "offscreen"
            && qgetenv("GSETTINGS_BACKEND") == "keyfile", "请通过隔离的视觉检查工具运行");
    const QDir out(argv[2]);
#if QT_VERSION_MAJOR >= 6
    const bool kirigami = QByteArray(argv[1]) == "kirigami";
    if (kirigami || QByteArray(argv[1]) == "quick") {
        // offscreen 默认忽略悬停，需要显式启用鼠标反馈。
        qputenv("QT_QUICK_CONTROLS_HOVER_ENABLED", "1");
        QGuiApplication app(argc, argv);
        QQmlApplicationEngine engine;
        QByteArray source = R"(
            import QtQuick
            import QtQuick.Controls
            import ThemeBridgeQt.Theme
        )";
        source += kirigami ? "KirigamiProbe" : "ApplicationWindow";
        source += R"({
                id: root
                visible: true
                readonly property QtObject inspectedTheme: ThemeBridge
        )";
        source += layers ? quickLayers : search ? R"(
                width: 256
                height: 72
                SearchField { objectName: "search"; anchors.centerIn: parent; width: 200 }
        )" : R"(
                width: 256
                height: 504
                Button { objectName: "button"; x: 72; y: 36 - height / 2; width: 112; text: "重置" }
                Button {
                    objectName: "suggested"; x: 72; y: 108 - height / 2; width: 112
                    text: "标为已读"; highlighted: true
                }
                Slider {
                    objectName: "slider"; x: 16; y: 180 - height / 2; width: 224
                    to: 100; value: 50; stepSize: 1
                }
                Switch {
                    objectName: "switch"; x: 128 - width / 2; y: 252 - height / 2
                    checked: true; padding: 0
                }
                TextField { objectName: "entry"; x: 16; y: 324 - height / 2; width: 224 }
                Frame {
                    id: card
                    Component.onCompleted: {
                        if ("platformCard" in root)
                            background = root.platformCard
                    }
                    x: 16; y: 396 - height / 2; width: 224
                    padding: ThemeBridge.nativeControls && !ThemeBridge.highContrast ? 0 : 1
                    ItemDelegate {
                        objectName: "selected"; width: card.availableWidth
                        text: "收藏"; highlighted: true
                        focusPolicy: Qt.StrongFocus
                        verticalPadding: 2; horizontalPadding: 15
                        leftInset: 0; rightInset: 0; topInset: 0; bottomInset: 0
                    }
                }
                Button {
                    objectName: "toggle"; x: 72; y: 468 - height / 2; width: 112
                    text: "收藏"; checkable: true; checked: true
                }
        )";
        // 启动器固定从项目根目录运行，按本次源码查找可选的 QML 组件。
        engine.loadData(source + "}", QUrl::fromLocalFile(QDir::current().filePath("tools/visual/Probe.qml")));
        auto *window = qobject_cast<QQuickWindow *>(engine.rootObjects().value(0));
        require(window && QQuickStyle::name() == "ThemeBridgeQt", "无法加载 ThemeBridgeQt Quick 样式");
        QJsonObject platform;
        if (kirigami) {
            platform = QJsonObject::fromVariantMap(window->property("platform").value<QJSValue>().toVariant().toMap());
            require(platform.value("loaded").toBool(), "Kirigami 平台主题、尺寸或 Quick 样式回退，"
                    + QString::fromUtf8(QJsonDocument(platform).toJson(QJsonDocument::Compact)));
        }
        if (layers) {
            window->resize(layers, 320);
            captureLayers(window, out, [&] { return window->grabWindow(); }, [window] {
                require(QMetaObject::invokeMethod(window, "selectSecond"), "Quick 选项未切换");
            });
            report(window->property("inspectedTheme").value<QObject *>(), true, platform);
            return 0;
        }
        QList<QObject *> controls;
        for (const auto &name : search ? QStringList{"search"} : names) {
            auto *control = window->findChild<QObject *>(name);
            require(control, "Quick 窗口缺少控件 " + name);
            controls << control;
        }
        capture(window, controls, out, [&] { return window->grabWindow(); });
        if (qEnvironmentVariableIsSet("TB_VISUAL_ROWS")) {
            auto *row = controls[names.indexOf("selected")];
            const auto content = row->property("contentItem").value<QQuickItem *>();
            require(content, "无法读取 Quick 行内容");
            typeMetrics = fontEvidence(row->property("font").value<QFont>(), row->property("text").toString());
            const auto at = content->mapToScene(QPointF(0, content->baselineOffset()));
            typeMetrics.insert("textOrigin", QJsonArray{at.x(), at.y() - names.indexOf("selected") * height});
        }
        report(window->property("inspectedTheme").value<QObject *>(), true, platform);
        return 0;
    }
#endif
    QApplication app(argc, argv);
    require(!app.style()->objectName().compare("ThemeBridgeQt", Qt::CaseInsensitive), "Qt 样式加载失败");
    QWidget window;
    if (layers) {
        window.resize(layers, 320);
        widgetLayers(window);
        captureLayers(window.windowHandle(), out, [&] { return window.grab().toImage(); }, [&] {
            for (auto list : window.findChildren<QListWidget *>()) list->setCurrentRow(1);
            window.findChild<QTabBar *>()->setCurrentIndex(1);
        });
        report(app.style(), false);
        return 0;
    }
    if (search) {
        window.resize(width, height);
        QLineEdit field(&window);
        field.setProperty("themeBridgeSearch", true);
        field.setFixedSize(200, field.sizeHint().height());
        field.move((width - field.width()) / 2, (height - field.height()) / 2);
        window.setFocus();
        window.show();
        capture(window.windowHandle(), {}, out, [&] { return window.grab().toImage(); });
        report(app.style(), false);
        return 0;
    }
    window.resize(width, height * names.size());
    QPushButton reset("重置", &window), finish("标为已读", &window);
    finish.setDefault(true);
    QSlider slider(Qt::Horizontal, &window);
    slider.setMinimumHeight(34);
    slider.setRange(0, 100);
    slider.setValue(50);
    QCheckBox numbers(&window);
    numbers.setProperty("themeBridgeSwitch", true);
    numbers.setFixedHeight(numbers.style()->pixelMetric(QStyle::PM_IndicatorHeight, nullptr, &numbers));
    numbers.setChecked(true);
    QLineEdit entry(&window);
    QListWidget selected(&window);
    selected.setProperty("themeBridgeCard", true);
    selected.viewport()->setAutoFillBackground(false);
    selected.addItem("收藏");
    selected.setCurrentRow(0);
    selected.ensurePolished();
    selected.setFixedHeight(selected.sizeHintForRow(0) + 2 * selected.frameWidth());
    QPushButton toggle("收藏", &window);
    toggle.setCheckable(true);
    toggle.setChecked(true);
    QList<QWidget *> controls{&reset, &finish, &slider, &numbers, &entry, &selected, &toggle};
    for (int i = 0; i < controls.size(); ++i) {
        auto *control = controls[i];
        control->adjustSize();
        // 与阅读清单一样，左右外边距各 8 像素，样式在控件内另留 4 像素。
        if (control == &entry || control == &selected)
            control->setFixedWidth(224);
        else if (control != &numbers)
            control->setFixedWidth(control == &slider ? 224 - 2 * 8 : 112);
        control->move((width - control->width()) / 2, i * height + (height - control->height()) / 2);
    }
    window.setFocus();
    window.show();
    capture(window.windowHandle(), QList<QObject *>(controls.cbegin(), controls.cend()), out,
            [&] { return window.grab().toImage(); });
    if (qEnvironmentVariableIsSet("TB_VISUAL_ROWS")) {
        typeMetrics = fontEvidence(selected.font(), selected.currentItem()->text());
        QStyleOptionViewItem option;
        option.initFrom(&selected);
        option.features |= QStyleOptionViewItem::HasDisplay;
        option.rect = selected.visualItemRect(selected.currentItem());
        option.text = selected.currentItem()->text();
        const auto text = app.style()->subElementRect(QStyle::SE_ItemViewItemText, &option, &selected);
        const auto start = selected.viewport()->mapTo(&window, text.topLeft());
        typeMetrics.insert("textBox", QJsonArray{start.x(), start.y() - names.indexOf("selected") * height,
                                                 text.width(), text.height()});
    }
    report(app.style(), false);
} catch (const std::runtime_error &error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
