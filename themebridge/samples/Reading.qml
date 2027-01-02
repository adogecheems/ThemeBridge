// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ThemeBridgeQt.Theme

ApplicationWindow {
    id: window
    title: "Qt Quick 主题预览"
    readonly property alias listCard: card
    property alias heading: headingLoader.sourceComponent

    function preparePreview(): bool {
        return true
    }

    // 先让样式插件载入 GNOME 字体，再以最终尺寸显示窗口。
    Component.onCompleted: {
        font = Application.font
        if (preparePreview())
            show()
        else
            Qt.exit(1)
    }
    width: 480
    readonly property bool showNavigation: Qt.application.arguments.includes("--navigation-preview")
    height: showNavigation ? 476 : 384
    minimumWidth: page.implicitWidth + page.anchors.leftMargin + page.anchors.rightMargin
    minimumHeight: page.implicitHeight + page.anchors.topMargin + page.anchors.bottomMargin
    property int selected: 1
    property var progress: [24, 68, 45]

    function setProgress(value: int) {
        let values = progress.slice()
        values[selected] = value
        progress = values
    }

    // Pango 保留分数像素，Qt 的字形按整数像素布局。补回每个全角字的间距。
    readonly property real em: window.font.pointSize > 0 ? window.font.pointSize * 96 / 72 : window.font.pixelSize
    readonly property real spacingCorrection: em - Math.round(em)

    ColumnLayout {
        id: page
        anchors.fill: parent
        anchors.margins: 24
        anchors.topMargin: 22
        spacing: 14
        RowLayout {
            Layout.fillHeight: false
            spacing: 8
            Loader {
                id: headingLoader
                sourceComponent: Label {
                    text: "阅读清单"
                    font.pixelSize: Math.round(window.em * 1.2)
                    font.letterSpacing: window.em * 1.2 - Math.round(window.em * 1.2)
                    font.bold: true
                    verticalAlignment: Text.AlignVCenter
                }
                Layout.preferredHeight: implicitHeight <= ThemeBridge.switchHeight + 1
                                      ? ThemeBridge.switchHeight : implicitHeight
                Layout.fillWidth: true
            }
            Label { font.letterSpacing: window.spacingCorrection; text: "显示序号" }
            Switch {
                id: numbers
                Accessible.name: "显示序号"
                checked: true
                padding: 0
            }
        }
        ColumnLayout {
            visible: window.showNavigation
            spacing: 0
            Layout.fillWidth: true
            ItemDelegate {
                text: "阅读清单"
                icon.name: "document-open-symbolic"
                highlighted: true
                Layout.fillWidth: true
            }
            ItemDelegate {
                text: "已归档"
                icon.name: "folder-symbolic"
                enabled: false
                Layout.fillWidth: true
            }
        }
        Frame {
            id: card
            Layout.fillWidth: true
            Layout.fillHeight: false
            padding: ThemeBridge.nativeControls && !ThemeBridge.highContrast ? 0 : 1
            ColumnLayout {
                anchors.fill: parent
                spacing: 1
                Repeater {
                    id: rows
                    model: ["设计中的留白", "色彩与构图", "版式的节奏"]
                    ItemDelegate {
                        required property int index
                        required property string modelData
                        Layout.fillWidth: true
                        // 与原生列表相同，40 像素只约束内容，大字号和主题留白另外计算。
                        Layout.minimumHeight: ThemeBridge.nativeControls
                            ? Math.max(40, implicitContentHeight) + topPadding + bottomPadding
                            : Math.max(40, implicitContentHeight, ThemeBridge.controlHeight + 6) + topPadding + bottomPadding
                        verticalPadding: 2 + (ThemeBridge.nativeControls ? Math.max(0, ThemeBridge.controlHeight - 34) / 2 : 0)
                        topPadding: verticalPadding - (index === 0 ? card.padding : 0)
                        bottomPadding: verticalPadding - (index === rows.count - 1 ? card.padding : 0)
                        font.letterSpacing: window.spacingCorrection
                        font.wordSpacing: -window.spacingCorrection
                        horizontalPadding: 16 - card.padding
                        leftInset: 0
                        rightInset: 0
                        topInset: 0
                        bottomInset: 0
                        text: (numbers.checked ? "0" + (index + 1) + "      " : "") + modelData
                        highlighted: window.selected === index
                        focusPolicy: highlighted || activeFocus ? Qt.StrongFocus : Qt.ClickFocus
                        onClicked: window.selected = index
                        function selectRow(target: int) {
                            if (target >= 0 && target < rows.count) {
                                window.selected = target
                                rows.itemAt(target).forceActiveFocus(Qt.TabFocusReason)
                            }
                        }
                        Keys.onUpPressed: selectRow(index - 1)
                        Keys.onDownPressed: selectRow(index + 1)
                    }
                }
            }
        }
        // Extra height belongs above the progress labels, never between rows.
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: caption.implicitHeight
            Layout.maximumHeight: Infinity
            Label {
                id: caption
                text: "阅读进度"
                font.letterSpacing: window.spacingCorrection
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignBottom
            }
            Label {
                text: slider.value.toFixed(0) + "%"
                Layout.alignment: Qt.AlignBottom
                Layout.preferredHeight: caption.implicitHeight
                verticalAlignment: Text.AlignVCenter
            }
        }
        Slider {
            id: slider
            Accessible.name: "阅读进度"
            Layout.fillWidth: true
            Layout.preferredWidth: implicitHeight
            // 两端滑块中心离边缘 14 像素，轨道保留 12 像素的边距。
            horizontalPadding: 4
            Binding {
                target: slider.background
                property: "width"
                value: slider.availableWidth - slider.implicitHandleWidth + 4
            }
            to: 100
            stepSize: 1
            value: window.progress[window.selected]
            onMoved: window.progress[window.selected] = Math.round(value)
            Keys.onPressed: event => {
                if (event.key === Qt.Key_Home || event.key === Qt.Key_End) {
                    window.setProgress(event.key === Qt.Key_Home ? from : to)
                    event.accepted = true
                }
            }
        }
        RowLayout {
            Layout.alignment: Qt.AlignRight
            Layout.fillHeight: false
            spacing: 10
            Button {
                font.letterSpacing: window.spacingCorrection
                text: "重置"
                onClicked: {
                    window.selected = 1
                    window.progress = [24, 68, 45]
                    numbers.checked = true
                }
            }
            Button {
                font.letterSpacing: window.spacingCorrection
                text: "标为已读"
                highlighted: true
                enabled: slider.value < 100
                onClicked: window.setProgress(100)
            }
        }
    }
}
