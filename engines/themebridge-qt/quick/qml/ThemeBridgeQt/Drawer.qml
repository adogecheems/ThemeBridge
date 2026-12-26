// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.Drawer {
    id: root
    palette.window: ThemeBridge.sidebar
    palette.dark: ThemeBridge.border
    background: Rectangle {
        color: root.palette.window
        border.width: ThemeBridge.highContrast ? 1 : 0
        border.color: root.palette.dark
        topLeftRadius: root.edge === Qt.RightEdge || root.edge === Qt.BottomEdge ? ThemeBridge.cardRadius : 0
        topRightRadius: root.edge === Qt.LeftEdge || root.edge === Qt.BottomEdge ? ThemeBridge.cardRadius : 0
        bottomLeftRadius: root.edge === Qt.RightEdge || root.edge === Qt.TopEdge ? ThemeBridge.cardRadius : 0
        bottomRightRadius: root.edge === Qt.LeftEdge || root.edge === Qt.TopEdge ? ThemeBridge.cardRadius : 0
    }
}
