// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

QtObject {
    // 沿可视父级查找，允许应用在分栏和控件之间插入布局或滚动容器。
    function flatBar(bar: Item): bool {
        for (let item = bar.parent; item; item = item.parent) {
            if (item instanceof T.Pane || item instanceof T.SplitView)
                return true
        }
        return false
    }

    // Kirigami 的侧抽屉使用模板控件，颜色由背景传达，未写入 Quick 色板。
    function sidebarBackground(item: Item): bool {
        for (let parent = item.parent; parent; parent = parent.parent) {
            // ThemeBridge 的 Pane 已向子级传递侧栏色，读取它的背景会触发尺寸绑定循环。
            if ("themeBridgeSecondary" in parent)
                return false
            const fill = (parent as T.Control)?.background?.color
            if (fill && fill.a)
                return fill === ThemeBridge.sidebar || fill === ThemeBridge.secondarySidebar
        }
        return false
    }

    function splitPane(item: Item): bool {
        for (let parent = item.parent; parent; parent = parent.parent) {
            if ((parent as T.SplitView)?.orientation === Qt.Horizontal)
                return true
        }
        return false
    }

    function sidebar(item) {
        while (item instanceof T.SplitView && item.count)
            item = item.itemAt(item.count - 1)
        return item && "themeBridgeSecondary" in item ? item : null
    }

    function secondary(item: Item): bool {
        // 兼容同级分栏及左右两种嵌套顺序。SplitView 会在子项与自身之间插入 contentItem。
        for (let child = item; child; child = child.parent) {
            const split = child.parent?.parent
            if (split instanceof T.SplitView && split.orientation === Qt.Horizontal) {
                for (let i = 1; i < split.count; ++i) {
                    if (split.itemAt(i) === child && sidebar(split.itemAt(i - 1)))
                        return true
                }
            }
        }
        return false
    }

    function beforeHandle(split, handle) {
        if (split.orientation === Qt.Horizontal) {
            for (let i = 0; i < split.count; ++i) {
                const child = split.itemAt(i)
                if (child && child.visible && child.x + child.width === handle.x)
                    return sidebar(child)
            }
        }
        return null
    }
}
