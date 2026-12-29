// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs as Dialogs

ScrollView {
    id: root
    property int count: 0
    property bool failed: false
    property color swatch: workspaceData.controls.color
    property string family: workspaceData.controls.font.split(" ")[0]
    property date date: new Date(workspaceData.controls.date + "T12:00:00")
    readonly property string dialog: colorPicker.visible ? "colorDialog" : fontPicker.visible ? "fontDialog" : ""
    readonly property var values: ({activations: count, loading: loading.running, error: failed ? "failed" : "",
                                    date: date.toLocaleDateString(Qt.locale("C"), "yyyy-MM-dd"),
                                    color: swatch.toString(), family: family, readonlyText: readonlyField.text})
    contentWidth: availableWidth
    Timer { id: notice; interval: 2500 }
    Timer { id: loading; interval: 1250; onTriggered: root.failed = true }
    ColumnLayout {
        width: root.availableWidth
        RowLayout {
            Button {
                id: action
                objectName: "tb:action"
                text: "执行"
                icon.name: "media-playback-start-symbolic"
                hoverEnabled: true
                onClicked: {
                    root.count++
                    notice.restart()
                }
                ToolTip {
                    visible: action.hovered && !action.pressed
                    delay: 700
                    text: workspaceData.controls.tooltip
                    onAboutToShow: contentItem.objectName = "tb:tooltip"
                }
            }
            Button { objectName: "tb:disabled"; enabled: false; text: "不可用" }
            TextField {
                id: readonlyField
                objectName: "tb:readonly"
                text: workspaceData.controls.readonly
                readOnly: true
                selectByMouse: true
                Layout.fillWidth: true
            }
        }
        RowLayout {
            Row {
                Button {
                    objectName: "tb:linkedLeft"
                    text: "左"
                    checkable: true
                    checked: true
                    autoExclusive: true
                }
                Button {
                    objectName: "tb:linkedRight"
                    text: "右"
                    checkable: true
                    autoExclusive: true
                }
            }
            Button {
                id: menuButton
                objectName: "tb:menuButton"
                text: "更多操作"
                onClicked: actions.open()
                Menu {
                    id: actions
                    popupType: Popup.Item
                    y: menuButton.height
                    onAboutToShow: {
                        contentItem.objectName = "tb:menuPopup"
                        itemAt(0).objectName = "tb:submenuTrigger"
                    }
                    onClosed: {
                        if (!popover.visible)
                            menuButton.forceActiveFocus()
                    }
                    Menu {
                        title: "发送到"
                        popupType: Popup.Item
                        onAboutToShow: contentItem.objectName = "tb:submenu"
                        Repeater {
                            model: workspaceData.devices
                            MenuItem {
                                required property var modelData
                                text: modelData.name
                                onTriggered: notice.restart()
                            }
                        }
                    }
                    MenuItem {
                        objectName: "tb:infoTrigger"
                        text: "查看信息"
                        onTriggered: Qt.callLater(function() { popover.open() })
                    }
                }
                Popup {
                    id: popover
                    popupType: Popup.Item
                    focus: true
                    contentItem: Label { objectName: "tb:popover"; text: workspaceData.controls.readonly }
                    onClosed: menuButton.forceActiveFocus()
                }
            }
            Button {
                objectName: "tb:load"
                text: "加载"
                enabled: !loading.running
                onClicked: {
                    root.failed = false
                    loading.restart()
                }
            }
            BusyIndicator {
                objectName: "tb:spinner"
                visible: running
                running: loading.running
            }
        }
        Label {
            objectName: "tb:notification"
            visible: notice.running
            text: workspaceData.controls.notice
        }
        Label {
            visible: !loading.running
            objectName: root.failed ? "tb:failure" : "tb:empty"
            text: root.failed ? workspaceData.errors.failed : workspaceData.controls.empty
        }
        RowLayout {
            Button {
                id: colorButton
                objectName: "tb:colorButton"
                text: "颜色 " + root.swatch
                onClicked: {
                    colorPicker.selectedColor = root.swatch
                    colorPicker.open()
                }
            }
            Button {
                id: fontButton
                objectName: "tb:fontButton"
                text: "字体 " + root.family
                onClicked: {
                    fontPicker.selectedFont = Qt.font({family: root.family, pointSize: 11})
                    fontPicker.open()
                }
            }
        }
        GroupBox {
            title: root.date.toLocaleDateString(Qt.locale("zh_CN"), "yyyy年M月d日")
            contentItem: ColumnLayout {
                DayOfWeekRow { Layout.fillWidth: true }
                MonthGrid {
                    objectName: "tb:calendar"
                    Layout.fillWidth: true
                    year: root.date.getFullYear()
                    month: root.date.getMonth()
                    onClicked: date => root.date = date
                }
            }
        }
    }
    Dialogs.ColorDialog {
        id: colorPicker
        title: "选择颜色"
        options: Dialogs.ColorDialog.DontUseNativeDialog
        onAccepted: root.swatch = selectedColor
        onRejected: colorButton.forceActiveFocus()
    }
    Dialogs.FontDialog {
        id: fontPicker
        title: "选择字体"
        options: Dialogs.FontDialog.DontUseNativeDialog
        onAccepted: root.family = selectedFont.family
        onRejected: fontButton.forceActiveFocus()
    }
}
