// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtCore

ApplicationWindow {
    id: window
    width: 560
    height: 440
    minimumWidth: 360
    minimumHeight: 240
    visible: true
    title: qsTr("每日清单")

    Settings {
        id: store
        location: StandardPaths.writableLocation(StandardPaths.GenericConfigLocation) + "/daily-checklist.ini"
        property string tasks: "[]"
    }
    ListModel { id: tasks }
    Component.onCompleted: {
        for (const task of JSON.parse(store.tasks))
            tasks.append(task)
    }
    function save() {
        const rows = []
        for (let index = 0; index < tasks.count; ++index) {
            const item = tasks.get(index)
            rows.push({name: item.name, done: item.done})
        }
        store.tasks = JSON.stringify(rows)
        store.sync()
    }
    function add() {
        if (draft.text.trim()) {
            tasks.append({name: draft.text.trim(), done: false})
            save()
            draft.clear()
            list.positionViewAtEnd()
        }
        draft.forceActiveFocus()
    }
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        spacing: 12
        Label {
            text: qsTr("每日清单")
            font.bold: true
        }
        RowLayout {
            Layout.fillWidth: true
            TextField {
                id: draft
                Layout.fillWidth: true
                placeholderText: qsTr("要做什么？")
                focus: true
                onAccepted: window.add()
            }
            Button {
                text: qsTr("添加")
                enabled: draft.text.trim().length > 0
                onClicked: window.add()
            }
        }
        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            model: tasks
            ScrollBar.vertical: ScrollBar {}
            Label {
                anchors.centerIn: parent
                visible: tasks.count === 0
                text: qsTr("输入第一项，按回车添加")
            }
            delegate: RowLayout {
                required property int index
                required property string name
                required property bool done
                width: list.width
                CheckBox {
                    id: complete
                    checked: parent.done
                    Accessible.name: parent.name
                    onToggled: {
                        tasks.setProperty(parent.index, "done", checked)
                        window.save()
                    }
                }
                Label {
                    Layout.fillWidth: true
                    text: parent.name
                    font.strikeout: complete.checked
                    wrapMode: Text.Wrap
                }
                Button {
                    text: qsTr("删除")
                    Accessible.name: qsTr("删除 %1").arg(parent.name)
                    onClicked: {
                        tasks.remove(parent.index)
                        window.save()
                    }
                }
            }
        }
    }
}
