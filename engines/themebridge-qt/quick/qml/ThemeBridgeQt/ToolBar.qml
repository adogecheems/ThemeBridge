// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.ToolBar {
    id: root
    readonly property Layers _themeBridgeLayers: Layers {}
    property bool themeBridgeFlat: _themeBridgeLayers.flatBar(root)
    spacing: ThemeBridge.toolbarSpacing
    leftPadding: SafeArea.margins.left + ThemeBridge.toolbarSpacing
    rightPadding: SafeArea.margins.right + ThemeBridge.toolbarSpacing
    topPadding: SafeArea.margins.top + ThemeBridge.toolbarSpacing
    bottomPadding: SafeArea.margins.bottom + ThemeBridge.toolbarSpacing
    background: Rectangle {
        implicitHeight: ThemeBridge.barHeight
        color: root.themeBridgeFlat ? "transparent" : ThemeBridge.bar
        Rectangle {
            visible: !root.themeBridgeFlat
            width: parent.width
            height: 1
            y: root.position === Basic.ToolBar.Header ? parent.height - 1 : 0
            color: ThemeBridge.border
        }
    }
}
