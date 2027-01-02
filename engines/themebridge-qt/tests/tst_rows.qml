// SPDX-License-Identifier: GPL-3.0-or-later
// 用同一委托检查普通列表、分组卡片和选区叠加。
import QtQuick
import QtQuick.Controls
import QtTest
import ThemeBridgeQt.Theme

Item {
    id: scene
    width: 500
    height: 360

    component Rows: ListView {
        width: 196
        height: 140
        model: 2
        delegate: ItemDelegate {
            required property int index
            text: "文件 " + index
            width: ListView.view.width
            hoverEnabled: true
        }
    }
    Rows { id: plain }
    Frame {
        x: 228
        Rows { id: grouped }
    }

    TestCase {
        name: "ListRows"
        when: windowShown
        function test_hover_data() {
            return [{tag: "plain", view: plain, card: false}, {tag: "card", view: grouped, card: true}]
        }

        function test_hover(data) {
            tryVerify(() => data.view.itemAtIndex(0) && data.view.itemAtIndex(1))
            const first = data.view.itemAtIndex(0)
            const other = data.view.itemAtIndex(1)
            mouseMove(first, 35, 10)
            tryCompare(first, "hovered", true)
            compare(other.hovered, false)
            const fill = first.background.color
            const hover = Qt.rgba(fill.r, fill.g, fill.b, fill.a)
            if (ThemeBridge.nativeControls && !ThemeBridge.highContrast && !ThemeBridge.layered
                    && ThemeBridge.styleId === "standard")
                compare(Math.round(hover.a * 100), data.card ? 3 : 4)
            compare(hover, data.card ? ThemeBridge.rows.fill(false, true, false) : ThemeBridge.listHover)
            mousePress(first, 35, 10, Qt.LeftButton)
            compare(first.background.color, ThemeBridge.rows.fill(false, true, true))
            mouseRelease(first, 35, 10, Qt.LeftButton)
            first.highlighted = true
            compare(first.background.color, ThemeBridge.rows.fill(true, true, false))
            mouseMove(other, 35, 10)
            tryCompare(first, "hovered", false)
            compare(first.background.color, ThemeBridge.rows.fill(true, false, false))
            compare(other.background.color, hover)
            first.highlighted = false
            mouseMove(scene, 485, 340)
            tryCompare(other, "hovered", false)
            compare(other.background.color.a, 0)
        }
    }
}
