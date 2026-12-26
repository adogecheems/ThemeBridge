// SPDX-License-Identifier: GPL-3.0-or-later
// Query the installed plugins through ordinary application APIs.
#include <QApplication>
#include <QPushButton>
#include <QStyle>
#if QT_VERSION >= QT_VERSION_CHECK(6, 0, 0)
#include <QQmlApplicationEngine>
#endif

int main(int argc, char **argv)
{
    QApplication app(argc, argv);
    if (argc != 6 || app.style()->objectName().compare("ThemeBridgeQt", Qt::CaseInsensitive))
        return 1;
    const QColor window(argv[2]), accent(argv[3]);
    const int height = QString(argv[4]).toInt();
    QPushButton button("OK");
    auto font = button.font();
    font.setPixelSize(10);
    button.setFont(font);
    if (button.palette().window().color() != window || button.palette().highlight().color() != accent
        || button.sizeHint().height() != height)
        return 2;
#if QT_VERSION >= QT_VERSION_CHECK(6, 0, 0)
    QQmlApplicationEngine engine;
    engine.loadData(R"(
        import QtQuick
        import QtQuick.Controls
        import ThemeBridgeQt.Theme
        Button {
            text: "OK"
            font.pixelSize: 10
            readonly property string styleId: ThemeBridge.styleId
            readonly property color surface: ThemeBridge.window
            readonly property color fill: ThemeBridge.accent
            readonly property real corner: background.radius
        }
    )");
    auto *quick = engine.rootObjects().value(0);
    if (!quick || quick->property("styleId").toString() != argv[1]
        || quick->property("surface").value<QColor>() != window
        || quick->property("fill").value<QColor>() != accent
        || quick->property("implicitHeight").toInt() != height
        || quick->property("corner").toInt() != QString(argv[5]).toInt())
        return 3;
#endif
}
