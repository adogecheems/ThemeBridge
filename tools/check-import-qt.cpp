// SPDX-License-Identifier: GPL-3.0-or-later
// Query the installed plugins through ordinary application APIs.
#include <QApplication>
#include <QLineEdit>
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
    if (argc != 13 || app.style()->objectName().compare("ThemeBridgeQt", Qt::CaseInsensitive))
        return 1;
    const QColor window(argv[2]), accent(argv[3]);
    const int height = QString(argv[4]).toInt();
    const QString drawing(argv[6]), requested(argv[7]), reason(argv[8]), field(argv[9]), drawingReason(argv[10]);
    const bool native = drawing == "native" || drawing == "relaxed" || drawing == "tinted";
    const bool contrast = reason == "high-contrast";
    const auto style = app.style();
    if (style->property("themeBridgeApiVersion").toInt() != 2
        || style->property("themeBridgeRequestedTheme").toString() != requested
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
    // 直接取样普通按钮和主按钮，并核对同色板的未选中切换按钮。
    auto fill = [&](QStyleOptionButton::ButtonFeatures features, bool enabled = true) {
        QStyleOptionButton option;
        option.initFrom(&button);
        option.text = button.text();
        option.features = features;
        option.state.setFlag(QStyle::State_Enabled, enabled);
        QImage image(120, height, QImage::Format_ARGB32_Premultiplied);
        image.fill(window);
        option.rect = image.rect();
        QPainter painter(&image);
        style->drawControl(QStyle::CE_PushButtonBevel, &option, &painter, &button);
        painter.end();
        return image.pixelColor(20, height / 2);
    };
    const QColor shared = *argv[11] ? QColor(argv[11]) : palette.button().color();
    const QColor ordinary = *argv[12] ? QColor(argv[12]) : shared;
    if (palette.button().color() != shared || fill({}) != ordinary)
        return 6;
    if (native) {
        QLineEdit entry;
        entry.resize(120, height);
        for (bool search : {false, true}) {
            entry.setProperty("themeBridgeSearch", search);
            const auto image = entry.grab().toImage();
            if (image.pixelColor(image.width() / 2, image.height() / 2) != shared)
                return 9;
        }
    }
    const auto disabled = fill({}, false);
    button.setCheckable(true);
    if (fill({}) != shared || fill({}, false) != disabled)
        return 7;
    button.setCheckable(false);
    button.setText({});
    if (fill({}) != shared)
        return 8;
    button.setText("OK");
    const QColor primary = fill(QStyleOptionButton::DefaultButton);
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
            readonly property int api: ThemeBridge.apiVersion
            readonly property color ordinary: background.color
            readonly property color shared: ThemeBridge.button
            Button { id: unavailable; enabled: false; text: "OK" }
            Button { id: iconOnly; display: Button.IconOnly; text: "OK" }
            Button { id: toggle; checkable: true; text: "OK" }
            TextField { id: entry }
            SearchField { id: search }
            readonly property bool fieldsMatch: entry.background.color === shared
                                             && search.background.color === shared
            readonly property bool isolated: unavailable.background.color === shared
                                           && iconOnly.background.color === shared
                                           && toggle.background.color === shared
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
    if (!quick || quick->property("api").toInt() != 2
        || quick->property("ordinary").value<QColor>() != ordinary
        || quick->property("shared").value<QColor>() != shared
        || (native && !quick->property("fieldsMatch").toBool())
        || !quick->property("isolated").toBool()
        || quick->property("requestedTheme").toString() != requested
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
