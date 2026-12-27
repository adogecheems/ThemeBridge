// SPDX-License-Identifier: GPL-3.0-or-later
// Query the installed plugins through ordinary application APIs.
#include <QApplication>
#include <QPushButton>
#include <QPainter>
#include <QStyleOptionButton>
#include <cmath>
#include <QStyle>
#if QT_VERSION >= QT_VERSION_CHECK(6, 0, 0)
#include <QQmlApplicationEngine>
#endif

int main(int argc, char **argv)
{
    QApplication app(argc, argv);
    if (argc != 11 || app.style()->objectName().compare("ThemeBridgeQt", Qt::CaseInsensitive))
        return 1;
    const QColor window(argv[2]), accent(argv[3]);
    const int height = QString(argv[4]).toInt();
    const QString drawing(argv[6]), requested(argv[7]), reason(argv[8]), field(argv[9]), drawingReason(argv[10]);
    const bool native = drawing == "native" || drawing == "relaxed" || drawing == "tinted";
    const bool contrast = reason == "high-contrast";
    const auto style = app.style();
    if (style->property("themeBridgeRequestedTheme").toString() != requested
        || style->property("themeBridgeStyleId").toString() != argv[1]
        || style->property("themeBridgeDrawingStyle").toString() != drawing
        || style->property("themeBridgeDrawingFallbackReason").toString() != drawingReason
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
    // 通过实际默认按钮核对主色。保留旧模板的白字对比度约束。
    QStyleOptionButton option;
    option.initFrom(&button);
    option.features = QStyleOptionButton::DefaultButton;
    option.state = QStyle::State_Enabled;
    QImage image(120, height, QImage::Format_ARGB32_Premultiplied);
    image.fill(window);
    option.rect = image.rect();
    QPainter painter(&image);
    style->drawControl(QStyle::CE_PushButtonBevel, &option, &painter, &button);
    painter.end();
    const QColor primary = image.pixelColor(20, height / 2);
    auto linear = [](double v) { return v <= .04045 ? v / 12.92 : std::pow((v + .055) / 1.055, 2.4); };
    const double y = .2126 * linear(primary.redF()) + .7152 * linear(primary.greenF()) + .0722 * linear(primary.blueF());
    if (native && !contrast ? primary != accent : 1.05 / (y + .05) < (contrast ? 7 : 4.5))
        return 5;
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
            readonly property string drawing: ThemeBridge.drawingStyle
            readonly property string drawingReason: ThemeBridge.drawingFallbackReason
            readonly property color primary: ThemeBridge.primary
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
        || quick->property("drawing").toString() != drawing
        || quick->property("drawingReason").toString() != drawingReason
        || quick->property("primary").value<QColor>() != primary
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
