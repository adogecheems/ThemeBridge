// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs as Dialogs

Page {
    id: root
    LayoutMirroring.enabled: Qt.application.layoutDirection === Qt.RightToLeft
    LayoutMirroring.childrenInherit: true
    required property var saved
    signal finished(var value)
    property string section: "general"
    readonly property string dialog: folder.visible ? "pathDialog" : ""
    readonly property var values: ({section: section, draftNotify: notify.checked,
                                   draftMode: autoMode.checked ? "auto" : "manual",
                                   draftProtocol: protocol.currentText, draftConnections: connections.value,
                                   draftVolume: volume.value, draftPath: path.text})
    function apply() {
        if (!path.text.trim()) {
            path.forceActiveFocus()
            return
        }
        finished(Object.assign({}, saved, {notify: notify.checked, mode: values.draftMode,
            protocol: protocol.currentText, connections: connections.value, volume: volume.value, path: path.text}))
    }
    Keys.onEscapePressed: finished(null)
    KeyNavigation.tab: general
    Component.onCompleted: Qt.callLater(() => root.forceActiveFocus())
    header: ToolBar {
        Label { text: "首选项"; font.bold: true; anchors.verticalCenter: parent.verticalCenter }
    }

    component Nav: ItemDelegate {
        required property int entry
        property bool stacked: false
        readonly property var topic: workspaceData.navigation[entry]
        objectName: "tb:" + (stacked ? "stacked." : "nav.") + topic.id
        text: topic.name
        icon.name: topic.icon
        display: stacked ? AbstractButton.TextUnderIcon : AbstractButton.TextBesideIcon
        highlighted: root.section === topic.id
        readonly property bool rowSelected: highlighted
        Layout.fillWidth: true
        onClicked: {
            root.section = topic.id
            forceActiveFocus(Qt.MouseFocusReason)
        }
    }
    RowLayout {
        anchors.fill: parent
        Pane {
            Layout.fillHeight: true
            contentItem: ColumnLayout {
                Nav { id: general; entry: 0; KeyNavigation.tab: network }
                Nav { id: network; entry: 1; KeyNavigation.tab: notify }
                Item { Layout.fillHeight: true }
            }
        }
        ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: availableWidth
            ColumnLayout {
                width: parent.width
                RowLayout {
                    Layout.alignment: Qt.AlignHCenter
                    Nav { id: stackedGeneral; entry: 0; stacked: true; KeyNavigation.tab: stackedNetwork }
                    Nav { id: stackedNetwork; entry: 1; stacked: true; KeyNavigation.tab: notify }
                }
                CardPanel {
                    objectName: "tb:group"
                    Layout.fillWidth: true
                    body: ColumnLayout {
                        Label { text: root.section === "general" ? "常规" : "网络"; font.bold: true }
                        CheckBox {
                            id: notify
                            objectName: "tb:notify"
                            text: "传输完成后通知"
                            checked: root.saved.notify
                            KeyNavigation.tab: autoMode
                        }
                        RowLayout {
                            RadioButton {
                                id: autoMode
                                objectName: "tb:auto"
                                text: "自动"
                                checked: root.saved.mode === "auto"
                            }
                            RadioButton {
                                objectName: "tb:manual"
                                text: "手动"
                                checked: root.saved.mode === "manual"
                            }
                        }
                        RowLayout {
                            Label { text: "传输协议" }
                            ComboBox {
                                id: protocol
                                objectName: "tb:protocol"
                                model: root.saved.protocols
                                currentIndex: model.indexOf(root.saved.protocol)
                                Component.onCompleted: popup.contentItem.objectName = "tb:protocolMenu"
                            }
                        }
                        RowLayout {
                            Label { text: "并发连接" }
                            SpinBox {
                                id: connections
                                objectName: "tb:connections"
                                from: 1
                                to: 32
                                editable: true
                                value: root.saved.connections
                            }
                        }
                        RowLayout {
                            Label { text: "通知音量" }
                            Slider {
                                id: volume
                                objectName: "tb:volume"
                                value: root.saved.volume
                                to: 100
                                stepSize: 1
                                Layout.fillWidth: true
                            }
                            Label { text: Math.round(volume.value) + "%" }
                        }
                        RowLayout {
                            TextField {
                                id: path
                                objectName: "tb:path"
                                Layout.fillWidth: true
                                placeholderText: "保存路径"
                                text: root.saved.path
                                selectByMouse: true
                            }
                            Button {
                                id: browse
                                objectName: "tb:browse"
                                text: "浏览"
                                KeyNavigation.tab: stackedGeneral
                                onClicked: folder.open()
                            }
                        }
                        Label {
                            objectName: "tb:invalid"
                            text: workspaceData.errors.invalid
                            visible: !path.text.trim()
                        }
                    }
                }
            }
        }
    }
    Dialogs.FolderDialog {
        id: folder
        title: "选择保存位置"
        options: Dialogs.FolderDialog.DontUseNativeDialog
        currentFolder: workspaceFiles
        onAccepted: {
            path.text = selectedFolder.toString()
            browse.forceActiveFocus()
        }
        onRejected: browse.forceActiveFocus()
    }
    footer: DialogButtonBox {
        objectName: "tb:footer"
        Button {
            objectName: "tb:cancel"
            text: "取消"
            DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            onClicked: root.finished(null)
        }
        Button {
            objectName: "tb:apply"
            text: "应用"
            highlighted: true
            DialogButtonBox.buttonRole: DialogButtonBox.ApplyRole
            onClicked: root.apply()
        }
    }
}
