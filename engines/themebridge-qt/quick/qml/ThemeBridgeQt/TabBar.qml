// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.TabBar {
    id: bar
    readonly property Layers _themeBridgeLayers: Layers {}
    property bool themeBridgeFlat: _themeBridgeLayers.flatBar(bar)
    padding: ThemeBridge.nativeControls ? 0 : 4
    horizontalPadding: themeBridgeFlat ? 8 : ThemeBridge.nativeControls ? 0 : 7
    spacing: themeBridgeFlat ? 8 : ThemeBridge.nativeControls ? 0 : 4
    background: Rectangle {
        color: bar.themeBridgeFlat ? "transparent" : ThemeBridge.tabBar
        radius: ThemeBridge.nativeControls ? 0 : ThemeBridge.cardRadius
        border.width: bar.themeBridgeFlat || (ThemeBridge.nativeControls && !ThemeBridge.highContrast) ? 0 : 1
        border.color: ThemeBridge.border
        Rectangle {
            visible: bar.themeBridgeFlat
            width: parent.width
            height: 1
            y: bar.position === Basic.TabBar.Header ? parent.height - 1 : 0
            color: ThemeBridge.border
        }
    }
}
