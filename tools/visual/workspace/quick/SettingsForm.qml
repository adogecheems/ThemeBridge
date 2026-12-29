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
    property bool invalidPath: false
    readonly property string dialog: folder.visible ? "pathDialog" : ""
    readonly property var values: ({section: section, draftNotify: notify.checked,
                                   draftMode: autoMode.checked ? "auto" : "manual",
                                   draftProtocol: protocol.currentText, draftConnections: connections.value,
                                   draftVolume: volume.value, draftPath: path.text})
    function apply() {
        if (!path.text.trim()) {
            invalidPath = true
            path.forceActiveFocus()
            return
        }
        finished(Object.assign({}, saved, {notify: notify.checked, mode: values.draftMode,
            protocol: protocol.currentText, connections: connections.value, volume: volume.value, path: path.text.trim()}))
    }
    Keys.onEscapePressed: finished(null)
    KeyNavigation.tab: general
    Component.onCompleted: Qt.callLater(() => cancelButton.forceActiveFocus())
    header: ToolBar {
        visible: !workspaceClassic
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
        Layout.fillWidth: !stacked
        function choose(reason) {
            root.section = topic.id
            forceActiveFocus(reason)
        }
        onClicked: choose(Qt.MouseFocusReason)
        Keys.onPressed: event => {
            const previous = stacked ? (root.mirrored ? Qt.Key_Right : Qt.Key_Left) : Qt.Key_Up
            const next = stacked ? (root.mirrored ? Qt.Key_Left : Qt.Key_Right) : Qt.Key_Down
            if (event.key !== previous && event.key !== next) return
            const entries = stacked ? [stackedGeneral, stackedNetwork] : [general, network]
            entries[event.key === previous ? 0 : 1].choose(Qt.TabFocusReason)
            event.accepted = true
        }
    }
    RowLayout {
        anchors.fill: parent
        Pane {
            Layout.fillHeight: true
            contentItem: ColumnLayout {
                Nav { id: general; entry: 0; KeyNavigation.tab: stackedGeneral }
                Nav { id: network; entry: 1; KeyNavigation.tab: notify }
                Item { Layout.fillHeight: true }
            }
        }
        ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentWidth: availableWidth
            ColumnLayout {
                width: parent.width
                RowLayout {
                    Layout.alignment: Qt.AlignLeft
                    Nav { id: stackedGeneral; entry: 0; stacked: true; KeyNavigation.tab: notify }
                    Nav { id: stackedNetwork; entry: 1; stacked: true; KeyNavigation.tab: notify }
                }
                CardPanel {
                    objectName: "tb:group"
                    Layout.fillWidth: true
                    body: ColumnLayout {
                        Label {
                            text: workspaceData.navigation.find(item => item.id === root.section).name + "设置"
                            font.bold: true
                        }
                        CheckBox {
                            id: notify
                            objectName: "tb:notify"
                            text: "传输完成后通知"
                            checked: root.saved.notify
                            KeyNavigation.tab: autoMode
                        }
                        RowLayout {
                            Label { text: "传输模式"; Layout.fillWidth: true }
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
                            Label { text: "传输协议"; Layout.fillWidth: true }
                            ComboBox {
                                id: protocol
                                objectName: "tb:protocol"
                                model: root.saved.protocols
                                currentIndex: model.indexOf(root.saved.protocol)
                                Component.onCompleted: popup.contentItem.objectName = "tb:protocolMenu"
                            }
                        }
                        RowLayout {
                            Label { text: "并发连接"; Layout.fillWidth: true }
                            SpinBox {
                                id: connections
                                objectName: "tb:connections"
                                from: 1
                                to: 64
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
                                snapMode: Slider.SnapAlways
                                Layout.fillWidth: true
                            }
                            Label { text: Math.round(volume.value) + "%" }
                        }
                        RowLayout {
                            Label { text: "保存路径" }
                            TextField {
                                id: path
                                objectName: "tb:path"
                                Layout.fillWidth: true
                                onTextChanged: root.invalidPath = false
                                text: root.saved.path
                                selectByMouse: true
                            }
                            Button {
                                id: browse
                                objectName: "tb:browse"
                                text: "浏览"
                                KeyNavigation.tab: cancelButton
                                onClicked: folder.open()
                            }
                        }
                        Label {
                            objectName: "tb:invalid"
                            text: workspaceData.errors.invalid
                            visible: root.invalidPath
                        }
                    }
                }
            }
        }
    }
    Dialogs.FolderDialog {
        id: folder
        title: "选择保存路径"
        options: Dialogs.FolderDialog.DontUseNativeDialog
        currentFolder: workspaceFiles
        onAccepted: {
            const chosen = selectedFolder.toString().replace(/\/$/, "")
            const base = workspaceFiles.toString().replace(/\/$/, "")
            if (chosen === base || chosen.startsWith(base + "/"))
                path.text = decodeURIComponent(chosen.split("/").pop())
            browse.forceActiveFocus()
        }
        onRejected: browse.forceActiveFocus()
    }
    footer: DialogButtonBox {
        objectName: "tb:footer"
        alignment: Qt.AlignRight
        Button {
            id: cancelButton
            KeyNavigation.tab: applyButton
            objectName: "tb:cancel"
            text: "取消"
            DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            onClicked: root.finished(null)
        }
        Button {
            id: applyButton
            KeyNavigation.tab: root.section === "general" ? general : network
            objectName: "tb:apply"
            text: "应用"
            highlighted: true
            DialogButtonBox.buttonRole: DialogButtonBox.ApplyRole
            onClicked: root.apply()
        }
    }
}
