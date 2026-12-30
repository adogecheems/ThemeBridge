// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ScrollView {
    id: root
    property var records: workspaceData.devices
    property string selected: records[0].id
    property bool expanded: false
    property string pending: ""
    readonly property var device: records.find(d => d.id === selected)
    readonly property var values: ({device: selected, deviceStatus: device.status,
                                    share: device.share, expanded: expanded, sent: !!device.sent})
    contentWidth: availableWidth
    function choose(key) {
        sent.stop()
        selected = key
        expanded = false
    }
    function update(key, changes) {
        records = records.map(d => d.id === key ? Object.assign({}, d, changes) : d)
    }
    Timer {
        id: pairing
        interval: workspaceData.pairTimeoutMs
        onTriggered: root.update(root.pending, {status: "timeout"})
    }
    ColumnLayout {
        width: parent.width
        Label {
            text: root.device.name
            font.bold: true
            Layout.fillWidth: true
            wrapMode: Text.Wrap
        }
        CardPanel {
            objectName: "tb:card"
            Layout.fillWidth: true
            body: ColumnLayout {
                RowLayout {
                    Label {
                        Layout.fillWidth: true
                        text: ({new: "等待配对", paired: "已连接", pairing: "等待设备响应",
                                timeout: workspaceData.errors.timeout, offline: "设备离线"})[root.device.status]
                        objectName: root.device.status === "timeout" ? "tb:timeout" : ""
                        wrapMode: Text.Wrap
                    }
                    BusyIndicator { running: root.device.status === "pairing"; visible: running }
                    Button {
                        visible: root.device.status === "new"
                        objectName: "tb:pair"
                        text: "配对"
                        onClicked: {
                            root.pending = root.selected
                            root.update(root.selected, {status: "pairing"})
                            pairing.restart()
                        }
                    }
                    Button {
                        visible: ["timeout", "offline"].includes(root.device.status)
                        objectName: root.device.status === "timeout" ? "tb:retry" : "tb:reconnect"
                        text: root.device.status === "timeout" ? "重试" : "重新连接"
                        onClicked: root.update(root.selected, {status: "paired"})
                    }
                }
                ToolSeparator { orientation: Qt.Horizontal; Layout.fillWidth: true }
                RowLayout {
                    visible: root.device.status === "paired"
                    Label { text: "电量" }
                    ProgressBar {
                        objectName: "tb:battery"
                        Layout.fillWidth: true
                        to: 100
                        value: root.device.battery
                    }
                    Label { text: root.device.battery + "%" }
                }
                ItemDelegate {
                    visible: root.device.status === "paired"
                    objectName: "tb:expand"
                    text: root.expanded ? "收起共享设置" : "展开共享设置"
                    icon.name: root.expanded ? "pan-down-symbolic" : "pan-end-symbolic"
                    Layout.fillWidth: true
                    readonly property bool rowSelected: root.expanded
                    onClicked: root.expanded = !root.expanded
                }
                RowLayout {
                    visible: root.expanded
                    Label {
                        text: "共享文件\n允许此设备接收传输任务"
                        wrapMode: Text.Wrap
                        Layout.fillWidth: true
                    }
                    Switch {
                        objectName: "tb:share"
                        checked: root.device.share
                        onToggled: root.update(root.selected, {share: checked})
                    }
                    Button {
                        objectName: "tb:send"
                        text: "发送"
                        icon.name: "mail-send-symbolic"
                        enabled: root.device.share
                        onClicked: {
                            root.update(root.selected, {sent: true})
                            sent.restart()
                        }
                    }
                }
                Label { text: "已加入传输队列"; visible: sent.running }
                Timer { id: sent; interval: 2000 }
            }
        }
    }
}
