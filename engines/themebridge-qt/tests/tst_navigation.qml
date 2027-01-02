// SPDX-License-Identifier: GPL-3.0-or-later
// 隔离会话设置标准导航参数后，运行 qmltestrunner -input 此文件。
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtTest
import ThemeBridgeQt.Theme

Item {
    id: scene
    width: 540
    height: 340

    component Entry: ItemDelegate {
        text: "网络"
        icon.name: "network-wired-symbolic"
        onClicked: highlighted = true
    }

    Component {
        id: host
        Pane {
            required property int hostSize
            padding: hostSize
            contentItem: ColumnLayout {
                spacing: parent.hostSize
                Entry { spacing: parent.parent.hostSize; Layout.fillWidth: true }
                Entry { spacing: parent.parent.hostSize; Layout.fillWidth: true }
            }
        }
    }
    ColumnLayout {
        x: 194
        width: 174
        RowLayout {
            Layout.fillWidth: true
            spacing: 24
            Entry { id: first; Layout.fillWidth: true; display: AbstractButton.TextUnderIcon }
            Entry { id: second; Layout.fillWidth: true; display: AbstractButton.TextUnderIcon }
        }
    }
    ColumnLayout {
        x: 380
        Entry { id: original; contentItem: Text { text: "自定" } }
        Entry { id: sibling }
    }

    Component {
        id: card
        Frame {
            width: 130
            height: 46
            padding: 1
            ItemDelegate {
                width: parent.width
                height: parent.height
                text: "笔记"
                highlighted: true
            }
        }
    }

    TestCase {
        name: "Navigation"
        when: windowShown
        function test_cardLabelFallback() {
            const frame = createTemporaryObject(card, scene)
            verify(frame)
            const row = frame.contentChildren[0]
            tryCompare(row.contentItem, "opacity", 0)
            row.font.pointSize = 16
            row.font.bold = true
            tryCompare(row.contentItem, "opacity", 1)
            compare(row.font.pointSize, 16)
            verify(row.font.bold)
            row.font = frame.font
            tryCompare(row.contentItem, "opacity", 0)
            frame.width = row.leftPadding + row.rightPadding + 6
            tryCompare(row.contentItem, "opacity", 1)
            frame.width = 130
            tryCompare(row.contentItem, "opacity", 0)
            row.text = "<b>笔记</b>"
            tryCompare(row.contentItem, "opacity", 1)
        }
        readonly property bool managed: (NavigationInput.profile.version === 1 || NavigationInput.profile.version === 2)
        function surface(button) {
            const loader = button.children.find(child => child instanceof Loader)
            return loader?.item ?? null
        }
        function visibleLabel(row) {
            const labels = row.children.filter(item => item.visible && item.text !== undefined)
            compare(labels.length, 1)
            return labels[0]
        }
        function test_metrics_data() {
            return [{tag: "small", hostSize: 8}, {tag: "large", hostSize: 24}]
        }
        function test_metrics(data) {
            const pane = createTemporaryObject(host, scene, {hostSize: data.hostSize})
            const column = pane.contentItem
            const a = column.children[0], b = column.children[1]
            waitForPolish(column)
            if (!managed) {
                compare(column.spacing, data.hostSize)
                compare(pane.padding, data.hostSize)
                compare(surface(a), null)
                compare(a.contentItem.spacing, data.hostSize)
                console.log("未接管间隔", column.spacing, a.contentItem.spacing, "首项", a.x, a.y, a.width, a.height)
                return
            }
            const values = NavigationInput.profile.horizontal.values
            const row = surface(a)
            compare(pane.padding, 0)
            compare(a.x, values.margin + values.inset)
            compare(a.y, a.x)
            compare(b.y - a.y - a.height, values.rowGap)
            const icon = row.children[0], text = visibleLabel(row)
            compare(text.text, a.text)
            verify(text.baselineOffset > 0 && text.baselineOffset <= text.height)
            compare(icon.width, values.iconSize)
            compare(text.x - icon.x - icon.width, values.gap)
            compare(a.width, row.width)
            compare(a.height, row.height)
            compare(a.implicitWidth, Math.ceil(text.implicitWidth) + 2 * row.px + values.iconSize + values.gap)
            console.log("宿主间距", data.hostSize, "横排", a.x, a.y, a.width, a.height,
                        "图文", text.x, "行距", column.spacing)
        }
        function test_plain() {
            const pane = createTemporaryObject(host, scene, {hostSize: 19})
            const entry = pane.contentItem.children[0]
            entry.icon.name = ""
            compare(surface(entry), null)
            compare(surface(pane.contentItem.children[1]), null)
            tryCompare(pane, "padding", 19)
            verify(entry.contentItem.visible)
            verify(entry.background.visible)
            tryCompare(pane.contentItem, "spacing", 19)
        }
        function test_stacked() {
            if (!managed) {
                compare(surface(first), null)
                return
            }
            const sizes = NavigationInput.profile.vertical.values
            compare(first.x, sizes.margin + sizes.inset)
            compare(first.y, first.x)
            compare(first.width, first.implicitWidth)
            compare(second.width, second.implicitWidth)
            compare(second.x - first.x - first.width, sizes.rowGap)
            const row = surface(first)
            const icon = row.children[0], label = visibleLabel(row)
            compare(label.y - icon.y - icon.height, sizes.gap)
            compare(icon.x, Math.floor((row.width - icon.width) / 2))
        }
        function test_wrapping() {
            if (!managed) skip("沿用宿主导航")
            const pane = createTemporaryObject(host, scene, {hostSize: 8})
            const entry = pane.contentItem.children[0]
            const row = surface(entry)
            const name = entry.text
            const size = entry.font.pointSize
            const single = visibleLabel(row)
            const height = single.height
            compare(single.text, name)
            entry.font.pointSize = size * 1.5
            tryVerify(() => visibleLabel(row).height > height)
            compare(visibleLabel(row).font.pointSize, entry.font.pointSize)
            entry.font.underline = true
            tryVerify(() => visibleLabel(row) instanceof Text)
            verify(visibleLabel(row).font.underline)
            entry.font.underline = false
            entry.text = name + "\n" + name
            waitForPolish(pane.contentItem)
            const wrapped = visibleLabel(row)
            compare(wrapped.text, entry.text)
            verify(wrapped instanceof Text)
            verify(wrapped.lineCount > 1)
            verify(row.implicitHeight >= wrapped.height + 2 * row.py)
            entry.text = name
            entry.font.pointSize = size
            tryCompare(single, "visible", true)
            compare(visibleLabel(row).text, name)
        }
        function test_input() {
            if (!managed) skip("沿用宿主导航")
            const row = surface(first)
            first.highlighted = false
            mouseClick(first, 1, 1)
            verify(first.highlighted)
            first.highlighted = false
            mousePress(first, first.width / 2, first.height / 2)
            mouseMove(scene, 10, 200)
            mouseRelease(scene, 10, 200)
            verify(!first.highlighted)
            first.enabled = false
            mouseClick(first, 2, 2)
            verify(!first.highlighted)
            first.enabled = true
            mouseMove(scene, 5, 5)
            first.forceActiveFocus(Qt.TabFocusReason)
            keyPress(Qt.Key_Space)
            tryCompare(row, "selector", "pressed+focus")
            keyRelease(Qt.Key_Space)
            tryCompare(row, "selector", "selected+focus")
            mouseMove(first, 2, 2)
            tryCompare(row, "selector", "selected+hover")
            mousePress(first, 1, 1)
            compare(row.selector, "selected+pressed")
            mouseMove(scene, 10, 200)
            mouseRelease(scene, 10, 200)
            tryCompare(row, "selector", "selected")
            first.enabled = false
            compare(row.selector, "selected+disabled")
            first.enabled = true
            second.highlighted = false
            mouseClick(second, -1, 1)
            verify(!second.highlighted)
            mouseClick(second, second.width - 1, second.height - 1)
            verify(second.highlighted)
        }
        function test_template() {
            compare(surface(original), null)
            compare(surface(sibling), null)
            compare(original.contentItem.text, "自定")
            verify(original.contentItem.visible)
            compare(original.themeBridgeNavigationFallback, managed)
        }
    }
}
