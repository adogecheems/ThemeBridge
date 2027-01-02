// SPDX-License-Identifier: GPL-3.0-or-later
// 用真实 SplitView 核对分栏成员、额外的可视父级和隐藏的相邻栏。
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtTest
import ThemeBridgeQt.Theme

Item {
    width: 720
    height: 360
    SplitView {
        id: split
        anchors.fill: parent
        Pane { id: first; SplitView.preferredWidth: 140 }
        Item { id: middle; visible: false; SplitView.preferredWidth: 60 }
        Item {
            id: container
            SplitView.fillWidth: true
            Pane { id: second; anchors.fill: parent }
        }
    }

    SplitView {
        id: nested
        width: 480
        height: 220
        background: Item {}
        Pane { id: left; SplitView.preferredWidth: 140 }
        Pane { id: right; SplitView.fillWidth: true }
    }

    SplitView {
        width: 500
        height: 240
        SplitView {
            SplitView.preferredWidth: 240
            Pane { id: nestedPane; SplitView.fillWidth: true }
            Item { id: nestedContent; visible: false; SplitView.preferredWidth: 80 }
        }
        Pane { id: trailing; SplitView.fillWidth: true }
    }

    TestCase {
        name: "PaneLayers"
        when: windowShown

        function init() {
            first.visible = true
            middle.visible = false
            split.orientation = Qt.Horizontal
            compare(split.count, 3)
            compare(split.itemAt(2), container)
        }

        function test_visibilityAndAxis() {
            // 最接近的可见栏决定相邻关系，普通内容栏不能传递侧栏用途。
            compare(first.themeBridgeSecondary, false)
            compare(second.themeBridgeSecondary, true)
            middle.visible = true
            compare(second.themeBridgeSecondary, false)
            middle.visible = false
            first.visible = false
            compare(second.themeBridgeSecondary, false)
            first.visible = true
            compare(second.themeBridgeSecondary, true)
            split.orientation = Qt.Vertical
            compare(second.themeBridgeSecondary, false)
        }

        function test_contentItemHierarchy() {
            // 只变更内部可视层次，分栏本身公开的成员、顺序和方向不变。
            const content = nested.contentItem
            const original = content.parent
            compare(right.themeBridgeSecondary, true)
            try {
                content.parent = nested.background
                compare(content.parent, nested.background)
                compare(nested.count, 2)
                compare(nested.itemAt(1), right)
                compare(right.themeBridgeSecondary, true)
                compare(left.themeBridgeSecondary, false)
            } finally {
                content.parent = original
            }
            compare(right.themeBridgeSecondary, true)
        }

        function test_lastVisibleMemberOfNestedSplit() {
            compare(trailing.themeBridgeSecondary, true)
            compare(trailing.background.color, ThemeBridge.secondarySidebar)
            nestedContent.visible = true
            compare(trailing.themeBridgeSecondary, false)
            compare(trailing.background.color, ThemeBridge.sidebar)
            nestedContent.visible = false
            nestedPane.visible = false
            compare(trailing.themeBridgeSecondary, false)
            nestedPane.visible = true
            compare(trailing.themeBridgeSecondary, true)
        }
    }
}
