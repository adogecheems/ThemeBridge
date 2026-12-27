// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ThemeBridgeQt.Theme

ApplicationWindow {
    id: window
    title: "Qt Quick 主题预览"
    visible: true
    width: 480
    height: 384
    minimumWidth: page.implicitWidth + page.anchors.leftMargin + page.anchors.rightMargin
    minimumHeight: page.implicitHeight + page.anchors.topMargin + page.anchors.bottomMargin
    property int selected: 1
    property var progress: [24, 68, 45]

    ColumnLayout {
        id: page
        anchors.fill: parent
        anchors.margins: 24
        anchors.topMargin: 22
        spacing: 14
        RowLayout {
            Layout.fillHeight: false
            spacing: 8
            Label {
                text: "阅读清单"
                font.pixelSize: Math.round(window.font.pixelSize * 1.2)
                font.bold: true
                Layout.fillWidth: true
            }
            Label { text: "显示序号" }
            Switch {
                id: numbers
                Accessible.name: "显示序号"
                checked: true
                padding: 0
            }
        }
        Frame {
            Layout.fillWidth: true
            Layout.fillHeight: false
            padding: ThemeBridge.nativeControls && !ThemeBridge.highContrast ? 0 : 1
            ColumnLayout {
                anchors.fill: parent
                spacing: 0
                Repeater {
                    model: ["设计中的留白", "色彩与构图", "版式的节奏"]
                    ItemDelegate {
                        required property int index
                        required property string modelData
                        Layout.fillWidth: true
                        Layout.minimumHeight: ThemeBridge.nativeControls ? implicitHeight : ThemeBridge.controlHeight + 10
                        verticalPadding: 2
                        horizontalPadding: 15
                        leftInset: 0
                        rightInset: 0
                        topInset: 0
                        bottomInset: 0
                        text: (numbers.checked ? "0" + (index + 1) + "      " : "") + modelData
                        highlighted: window.selected === index
                        onClicked: window.selected = index
                    }
                }
            }
        }
        // Extra height belongs above the progress labels, never between rows.
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 22
            Layout.maximumHeight: Infinity
            Label { text: "阅读进度"; Layout.fillWidth: true; Layout.alignment: Qt.AlignBottom }
            Label { text: slider.value.toFixed(0) + "%"; Layout.alignment: Qt.AlignBottom }
        }
        Slider {
            id: slider
            Accessible.name: "阅读进度"
            Layout.fillWidth: true
            to: 100
            stepSize: 1
            value: window.progress[window.selected]
            onMoved: window.progress[window.selected] = Math.round(value)
        }
        RowLayout {
            Layout.alignment: Qt.AlignRight
            Layout.fillHeight: false
            spacing: 10
            Button {
                text: "重置"
                onClicked: {
                    window.selected = 1
                    window.progress = [24, 68, 45]
                    numbers.checked = true
                }
            }
            Button {
                text: "标为已读"
                highlighted: true
                enabled: slider.value < 100
                onClicked: {
                    let values = window.progress.slice()
                    values[window.selected] = 100
                    window.progress = values
                }
            }
        }
    }
}
