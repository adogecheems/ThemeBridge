// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls
import ThemeBridgeQt as Style
import ThemeBridgeQt.Theme

Button {
    id: button
    text: "主题检查"
    Component.onCompleted: {
        console.info("ThemeBridge:" + JSON.stringify({
            loaded: button instanceof Style.Button && button.background.control === button
                    && button.background.implicitHeight === ThemeBridge.controlHeight,
            requestedTheme: ThemeBridge.requestedTheme,
            apiVersion: ThemeBridge.apiVersion,
            requestedDrawingStyle: ThemeBridge.requestedDrawingStyle,
            drawingStyle: ThemeBridge.drawingStyle,
            drawingFallbackReason: ThemeBridge.drawingFallbackReason,
            styleId: ThemeBridge.styleId,
            fallbackReason: ThemeBridge.fallbackReason,
            validationField: ThemeBridge.validationField
        }))
        Qt.quit()
    }
}
