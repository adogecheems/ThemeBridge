// SPDX-License-Identifier: GPL-3.0-or-later
// Local preview. All data, including the simulated transfers, stays in memory.
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: window
    visible: true
    width: 820
    height: 550
    minimumWidth: 730
    minimumHeight: Math.max(530, page.implicitHeight + header.height + 42)
    title: "文件同步"

    property int currentFolder: 0
    readonly property var folders: [
        { name: "工作文档", icon: "folder-documents-symbolic", path: "~/Documents/工作文档" },
        { name: "照片", icon: "folder-pictures-symbolic", path: "~/Pictures/照片" },
        { name: "音乐", icon: "folder-music-symbolic", path: "~/Music/音乐" },
        { name: "项目", icon: "folder-projects-symbolic", path: "~/Projects" },
        { name: "共享文件", icon: "folder-publicshare-symbolic", path: "~/Public" }
    ]

    function resetSettings() {
        automatic.checked = true
        interval.currentIndex = 1
        limit.value = 8
        location.text = folders[currentFolder].path
        wifi.checked = true
        skipHidden.checked = true
        keepBoth.checked = true
        backups.value = 3
    }

    Timer {
        id: transfer
        interval: 120
        repeat: true
        onTriggered: {
            progress.value++
            if (progress.value >= progress.to) {
                stop()
                history.insert(0, { folder: window.folders[window.currentFolder].name, time: "刚刚" })
            }
        }
    }
    ListModel {
        id: history
        ListElement { folder: "工作文档"; time: "今天  14:30" }
        ListElement { folder: "照片"; time: "今天  12:15" }
        ListElement { folder: "共享文件"; time: "昨天  18:40" }
    }

    header: ToolBar {
        implicitHeight: Math.max(48, menuButton.implicitHeight + 10)
        ToolButton {
            id: menuButton
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            icon.name: "open-menu-symbolic"
            text: "菜单"
            display: AbstractButton.IconOnly
            onClicked: menu.open()
            Menu {
                id: menu
                y: menuButton.height
                MenuItem { text: "恢复默认设置"; onTriggered: window.resetSettings() }
                MenuSeparator {}
                MenuItem { text: "退出"; onTriggered: window.close() }
            }
        }
        Label { anchors.centerIn: parent; text: window.title; font.bold: true }
        ToolButton {
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            icon.name: "help-about-symbolic"
            text: "关于"
            display: AbstractButton.IconOnly
            onClicked: about.open()
        }
    }
    Dialog {
        id: about
        anchors.centerIn: parent
        modal: true
        title: "文件同步"
        standardButtons: Dialog.Ok
        Label { text: "这是 Qt Quick 主题预览，所有文件和同步进度均为模拟数据。" }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0
        Pane {
            Layout.fillHeight: true
            Layout.preferredWidth: 184
            padding: 8
            ColumnLayout {
                width: parent.width
                spacing: 4
                Label {
                    text: "同步文件夹"
                    font.bold: true
                    opacity: 0.75
                    Layout.margins: 10
                }
                Repeater {
                    model: window.folders
                    ItemDelegate {
                        required property int index
                        required property var modelData
                        Layout.fillWidth: true
                        icon.name: modelData.icon
                        icon.width: 18
                        icon.height: 18
                        text: modelData.name
                        highlighted: window.currentFolder === index
                        onClicked: {
                            if (highlighted)
                                return
                            transfer.stop()
                            window.currentFolder = index
                            location.text = modelData.path
                            progress.value = 0
                            tabs.currentIndex = 0
                        }
                    }
                }
            }
        }
        ToolSeparator { Layout.fillHeight: true; padding: 0 }
        ColumnLayout {
            id: page
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: 26
            Layout.rightMargin: 26
            Layout.topMargin: 18
            Layout.bottomMargin: 20
            spacing: 16

            TabBar {
                id: tabs
                Layout.fillWidth: true
                TabButton { text: "同步设置" }
                TabButton { text: "同步记录" }
                TabButton { text: "高级选项" }
            }
            StackLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: tabs.currentIndex
                ColumnLayout {
                    spacing: 14
                    GroupBox {
                        title: "同步计划"
                        Layout.fillWidth: true
                        horizontalPadding: 16
                        verticalPadding: 12
                        GridLayout {
                            anchors.fill: parent
                            columns: 2
                            rowSpacing: 8
                            Label { text: "自动同步"; Layout.fillWidth: true }
                            Switch { id: automatic; checked: true; Layout.alignment: Qt.AlignRight }
                            Label { text: "同步间隔"; enabled: automatic.checked }
                            ComboBox {
                                id: interval
                                Layout.alignment: Qt.AlignRight
                                Layout.preferredWidth: 148
                                model: ["5 分钟", "15 分钟", "30 分钟", "1 小时"]
                                currentIndex: 1
                                enabled: automatic.checked
                            }
                            Label { text: "上传速度上限" }
                            RowLayout {
                                Layout.alignment: Qt.AlignRight
                                spacing: 14
                                Slider {
                                    id: limit
                                    Layout.preferredWidth: 180
                                    from: 1
                                    to: 12
                                    stepSize: 1
                                    value: 8
                                }
                                Label {
                                    Layout.preferredWidth: 70
                                    horizontalAlignment: Text.AlignRight
                                    text: Math.round(limit.value) + " MB/s"
                                }
                            }
                        }
                    }
                    GroupBox {
                        title: "本地文件夹"
                        Layout.fillWidth: true
                        horizontalPadding: 16
                        verticalPadding: 10
                        ColumnLayout {
                            anchors.fill: parent
                            spacing: 6
                            TextField {
                                id: location
                                Layout.fillWidth: true
                                text: window.folders[window.currentFolder].path
                                placeholderText: "输入本地路径"
                                enabled: !transfer.running
                            }
                            CheckBox { id: skipHidden; checked: true; text: "忽略隐藏文件" }
                        }
                    }
                    Item { Layout.fillHeight: true }
                }
                Frame {
                    ListView {
                        anchors.fill: parent
                        clip: true
                        model: history
                        ScrollBar.vertical: ScrollBar {}
                        delegate: ItemDelegate {
                            required property string folder
                            required property string time
                            width: ListView.view.width
                            text: folder + "    ·    已同步"
                            Label {
                                anchors.right: parent.right
                                anchors.rightMargin: 12
                                anchors.verticalCenter: parent.verticalCenter
                                text: parent.time
                                opacity: 0.7
                            }
                        }
                    }
                }
                ColumnLayout {
                    Label { text: "文件冲突处理"; font.bold: true }
                    RadioButton { id: keepBoth; checked: true; text: "保留两个版本" }
                    RadioButton { text: "保留较新的版本" }
                    RowLayout {
                        Label { text: "保留历史版本数" }
                        SpinBox { id: backups; from: 1; to: 10; value: 3 }
                    }
                    Item { Layout.fillHeight: true }
                }
            }
            RowLayout {
                spacing: 14
                Label { text: transfer.running ? "正在同步" : progress.value === 100 ? "同步完成" : "同步进度" }
                ProgressBar {
                    id: progress
                    Layout.fillWidth: true
                    to: 100
                    value: 64
                }
                Label { text: progress.value + "%" }
            }
            RowLayout {
                spacing: 10
                CheckBox { id: wifi; checked: true; text: "仅在无线网络下同步" }
                Item { Layout.fillWidth: true }
                Button { text: "重置"; enabled: !transfer.running; onClicked: window.resetSettings() }
                Button {
                    highlighted: true
                    text: transfer.running ? "暂停同步" : "立即同步"
                    enabled: location.text.trim().length > 0
                    onClicked: {
                        if (progress.value === progress.to)
                            progress.value = 0
                        transfer.running = !transfer.running
                    }
                }
            }
        }
    }
}
