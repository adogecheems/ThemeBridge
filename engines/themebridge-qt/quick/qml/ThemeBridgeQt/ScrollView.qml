// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme
import QtQuick.Templates as T

Basic.ScrollView {
    id: root
    readonly property Layers _themeBridgeLayers: Layers {}
    // 列表与表格填满整个视口，编辑器和自绘画布保留自己的背景。
    background: Rectangle {
        color: ThemeBridge.layered && root.palette.window === ThemeBridge.window
               && !root._themeBridgeLayers.sidebarBackground(root)
               && (root.contentItem instanceof ListView || root.contentItem instanceof GridView
                   || root.contentItem instanceof TableView) ? ThemeBridge.browse : "transparent"
    }
    T.ScrollBar.vertical: ScrollBar {
        parent: root
        x: root.mirrored ? 0 : root.width - width
        y: root.topPadding
        height: root.availableHeight
        active: root.T.ScrollBar.horizontal?.active ?? false
    }
    T.ScrollBar.horizontal: ScrollBar {
        parent: root
        x: root.leftPadding
        y: root.height - height
        width: root.availableWidth
        active: root.T.ScrollBar.vertical?.active ?? false
    }
}
