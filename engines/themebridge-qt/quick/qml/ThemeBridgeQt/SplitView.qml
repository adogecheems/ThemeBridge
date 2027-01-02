// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic as Basic
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

Basic.SplitView {
    id: split
    readonly property Layers _themeBridgeLayers: Layers {}
    handle: Rectangle {
        id: divider
        readonly property bool horizontal: split.orientation === Qt.Horizontal
        readonly property var sidebar: split._themeBridgeLayers.beforeHandle(split, divider)
        implicitWidth: horizontal ? 1 : split.width
        implicitHeight: horizontal ? split.height : 1
        color: T.SplitHandle.pressed || T.SplitHandle.hovered ? ThemeBridge.thumb
             : !sidebar ? ThemeBridge.border
             : sidebar.themeBridgeSecondary ? ThemeBridge.secondarySidebarBorder : ThemeBridge.sidebarBorder
        // 分隔线只画一个像素。热区内的按下由抓手子项接收，防止相邻滚动视图
        // 在拖过启动距离后夺走鼠标。尺寸、限位与释放仍由 SplitView 处理。
        containmentMask: grip
        MouseArea {
            id: grip
            preventStealing: true
            cursorShape: divider.horizontal ? Qt.SplitHCursor : Qt.SplitVCursor
            x: divider.horizontal ? -3 : 0
            y: divider.horizontal ? 0 : -3
            width: divider.width - 2 * x
            height: divider.height - 2 * y
        }
    }
}
