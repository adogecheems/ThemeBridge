// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.Drawer {
    id: root
    palette.window: Adw.sidebar
    palette.dark: Adw.border
    background: Rectangle {
        color: root.palette.window
        border.width: Adw.highContrast ? 1 : 0
        border.color: root.palette.dark
        topLeftRadius: root.edge === Qt.RightEdge || root.edge === Qt.BottomEdge ? Adw.cardRadius : 0
        topRightRadius: root.edge === Qt.LeftEdge || root.edge === Qt.BottomEdge ? Adw.cardRadius : 0
        bottomLeftRadius: root.edge === Qt.RightEdge || root.edge === Qt.TopEdge ? Adw.cardRadius : 0
        bottomRightRadius: root.edge === Qt.LeftEdge || root.edge === Qt.TopEdge ? Adw.cardRadius : 0
    }
}
