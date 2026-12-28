// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls
import org.kde.kirigami.platform as Platform

Control {
    id: control

    Component.onCompleted: {
        // 平台主题与尺寸可以分别回退，常规 Quick 插件已加载也不能代替这两项检查。
        const theme = control.Platform.Theme.themeBridge
        const loaded = !!theme && Platform.Units.themeBridgeUnits === true
        console.info("ThemeBridge:" + JSON.stringify(loaded ? {
            loaded: true,
            requestedTheme: theme.requestedTheme,
            styleId: theme.styleId,
            requestedDrawingStyle: theme.requestedDrawingStyle,
            drawingStyle: theme.drawingStyle,
            drawingFallbackReason: theme.drawingFallbackReason,
            fallbackReason: theme.fallbackReason,
            validationField: theme.validationField
        } : {loaded: false}))
        Qt.quit()
    }
}
