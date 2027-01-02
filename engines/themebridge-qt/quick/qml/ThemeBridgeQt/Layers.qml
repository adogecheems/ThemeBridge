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
        while (item instanceof T.SplitView) {
            let last = null
            for (let i = item.count - 1; i >= 0; --i) {
                const pane = item.itemAt(i)
                if (pane?.visible) {
                    last = pane
                    break
                }
            }
            item = last
        }
        return item && "themeBridgeSecondary" in item ? item : null
    }

    function secondary(item: Item): bool {
        // 用公开成员顺序匹配可视父链，允许 SplitView 在内容和分栏之间增加容器。
        const chain = []
        for (let node = item; node; node = node.parent) {
            if (node instanceof T.SplitView && node.orientation === Qt.Horizontal) {
                let previous = null
                for (let i = 0; i < node.count; ++i) {
                    const pane = node.itemAt(i)
                    if (chain.includes(pane)) {
                        if (sidebar(previous))
                            return true
                        break
                    }
                    if (pane?.visible)
                        previous = pane
                }
            }
            chain.push(node)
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
