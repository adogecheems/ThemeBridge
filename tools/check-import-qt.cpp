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
    if (argc != 9 || app.style()->objectName().compare("ThemeBridgeQt", Qt::CaseInsensitive))
        return 1;
    const QColor window(argv[2]), accent(argv[3]);
    const int height = QString(argv[4]).toInt();
    const QString requested(argv[6]), reason(argv[7]), field(argv[8]);
    const bool contrast = reason == "high-contrast";
    const auto style = app.style();
    if (style->property("themeBridgeRequestedTheme").toString() != requested
        || style->property("themeBridgeStyleId").toString() != argv[1]
        || !style->property("themeBridgeFallbackReason").isValid()
        || style->property("themeBridgeFallbackReason").toString() != reason
        || !style->property("themeBridgeValidationField").isValid()
        || style->property("themeBridgeValidationField").toString() != field)
        return 4;
    QPushButton button("OK");
    auto font = button.font();
    font.setPixelSize(10);
    button.setFont(font);
    const auto palette = button.palette();
    // 高对比度下选区会加深，文字使用纯黑或纯白。
    if (palette.window().color() != window || button.sizeHint().height() != height
        || (contrast ? palette.buttonText().color() != (window.lightness() > 127 ? Qt::black : Qt::white)
                     : palette.highlight().color() != accent))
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
            readonly property string requestedTheme: ThemeBridge.requestedTheme
            readonly property string styleId: ThemeBridge.styleId
            readonly property string fallbackReason: ThemeBridge.fallbackReason
            readonly property string validationField: ThemeBridge.validationField
            readonly property bool highContrast: ThemeBridge.highContrast
            readonly property color surface: ThemeBridge.window
            readonly property color fill: ThemeBridge.accent
            readonly property real corner: background.radius
        }
    )");
    auto *quick = engine.rootObjects().value(0);
    if (!quick || quick->property("requestedTheme").toString() != requested
        || quick->property("styleId").toString() != argv[1]
        || quick->property("fallbackReason").toString() != reason
        || quick->property("validationField").toString() != field
        || quick->property("highContrast").toBool() != contrast
        || quick->property("surface").value<QColor>() != window
        || quick->property("fill").value<QColor>() != accent
        || quick->property("implicitHeight").toInt() != height
        || quick->property("corner").toInt() != QString(argv[5]).toInt())
        return 3;
#endif
}
