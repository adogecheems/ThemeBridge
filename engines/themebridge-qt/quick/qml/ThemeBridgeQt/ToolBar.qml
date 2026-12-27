// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.ToolBar {
    id: root
    readonly property Layers _themeBridgeLayers: Layers {}
    property bool themeBridgeFlat: _themeBridgeLayers.flatBar(root)
    leftPadding: SafeArea.margins.left + 6
    rightPadding: SafeArea.margins.right + 6
    topPadding: SafeArea.margins.top + 6
    bottomPadding: SafeArea.margins.bottom + 6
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
