// SPDX-License-Identifier: GPL-3.0-or-later
// 使用打包的样式和 Qt 的原生 SplitView，空白区域与可滚动表格都要能完成拖动。
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Templates as T
import QtTest

Item {
    id: scene
    width: 680
    height: 680

    SplitView {
        id: view
        width: 638
        height: 638

        TableView {
            id: records
            SplitView.fillHeight: true
            SplitView.fillWidth: true
            SplitView.minimumHeight: 90
            SplitView.minimumWidth: 90
            clip: true
            model: 80
            delegate: T.TableViewDelegate {
                implicitWidth: records.width
                implicitHeight: 34
                MouseArea {
                    anchors.fill: parent
                    onClicked: ++scene.clicks
                }
            }
        }
        Item {
            id: details
            SplitView.minimumHeight: 60
            SplitView.minimumWidth: 60
            MouseArea {
                anchors.fill: parent
                onClicked: ++scene.clicks
            }
        }
    }
    property int clicks: 0

    TestCase {
        name: "SplitHandle"
        when: windowShown

        function test_drag_data() {
            return [
                {tag: "vertical", vertical: true, mirrored: false, delta: -48},
                {tag: "vertical-reverse", vertical: true, mirrored: false, delta: 48},
                {tag: "horizontal", vertical: false, mirrored: false, delta: -48},
                {tag: "horizontal-mirrored", vertical: false, mirrored: true, delta: 48}
            ]
        }

        function test_drag(data) {
            view.orientation = data.vertical ? Qt.Vertical : Qt.Horizontal
            scene.LayoutMirroring.enabled = data.mirrored
            scene.LayoutMirroring.childrenInherit = true
            details.SplitView.preferredWidth = Qt.binding(() => view.width / 3)
            details.SplitView.preferredHeight = Qt.binding(() => view.height / 3)
            wait(120)
            compare(view.mirrored, data.mirrored)
            const handle = view.children.find(item => item.containmentMask)
            verify(handle !== undefined)
            const origin = () => data.vertical ? handle.y : handle.x
            const start = origin()
            const pos = Math.floor(start + .5)
            const x = delta => data.vertical ? 100 : pos + delta
            const y = delta => data.vertical ? pos + delta : 100
            const clicks = scene.clicks
            mouseMove(view, x(0), y(0))
            mousePress(view, x(0), y(0))
            try {
                verify(view.resizing)
                verify(handle.T.SplitHandle.pressed)
                for (let i = 1; i <= 8; ++i) {
                    const distance = data.delta * i / 8
                    mouseMove(view, x(distance), y(distance), 20, Qt.LeftButton)
                    tryVerify(() => Math.abs(origin() - start - distance) < .001, 280)
                }
            } finally {
                mouseRelease(view, x(data.delta), y(data.delta))
            }
            verify(!view.resizing)
            verify(!handle.T.SplitHandle.pressed)
            compare(scene.clicks, clicks)
            // 热区以外的指针必须落入相邻控件。单击分隔本身不应改变分配。
            const end = origin()
            mouseClick(view, x(data.delta), y(data.delta))
            compare(origin(), end)
            for (const side of [-9, 9]) {
                mouseClick(view, x(data.delta + side), y(data.delta + side))
                wait(45)
            }
            compare(scene.clicks, clicks + 2)
            compare(origin(), end)
            // 收窄再展开。拖动轴应保留手动分配，另一轴仍按应用的绑定更新。
            const extent = () => data.vertical ? details.height : details.width
            const untouched = () => data.vertical ? details.SplitView.preferredWidth
                                                 : details.SplitView.preferredHeight
            const preferred = extent()
            try {
                view.width -= 60
                view.height -= 60
                tryVerify(() => Math.abs(origin() - end + 60) < .001, 500)
                compare(untouched(), 578 / 3)
                compare(extent(), preferred)
            } finally {
                view.width = view.height = 638
            }
            tryVerify(() => Math.abs(origin() - end) < .001)
        }
    }
}
