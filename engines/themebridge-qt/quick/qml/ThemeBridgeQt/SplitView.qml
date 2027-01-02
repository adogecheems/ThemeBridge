// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic as Basic
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

Basic.SplitView {
    id: split
    readonly property Layers _themeBridgeLayers: Layers {}
    // Qt 拖动时更新首选尺寸，却保留原始绑定。父项缩放会再次求值并抹去手动分配。
    // 只提交用户实际拖动过的轴和面板，单击、填充项和其余面板继续使用原约束。
    property var _dragStart: []
    onResizingChanged: {
        if (resizing) {
            const panes = []
            for (let i = 0; i < count; ++i) {
                const pane = itemAt(i)
                if (!pane.visible) continue
                const horizontal = orientation === Qt.Horizontal
                panes.push({pane, horizontal, size: horizontal ? pane.width : pane.height,
                            preferred: horizontal ? pane.T.SplitView.preferredWidth : pane.T.SplitView.preferredHeight})
            }
            _dragStart = panes
        } else {
            for (const start of _dragStart) {
                const pane = start.pane
                if (!pane || !pane.visible || pane.T.SplitView.view !== split) continue
                const sizes = pane.T.SplitView
                if (start.horizontal && pane.width !== start.size && sizes.preferredWidth !== start.preferred)
                    sizes.preferredWidth = pane.width
                if (!start.horizontal && pane.height !== start.size && sizes.preferredHeight !== start.preferred)
                    sizes.preferredHeight = pane.height
            }
            _dragStart = []
        }
    }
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
