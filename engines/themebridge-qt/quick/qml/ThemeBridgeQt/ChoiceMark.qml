// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

Rectangle {
    id: mark
    required property T.AbstractButton control
    property var form: null
    readonly property bool contrast: form?.stroke === 2
    readonly property color symbol: contrast ? form.onAccent : ThemeBridge.accentText
    property bool radio: false
    property bool trailing: false
    property int checkState: control.checked ? Qt.Checked : Qt.Unchecked
    readonly property bool filled: checkState !== Qt.Unchecked

    implicitWidth: ThemeBridge.indicatorSize
    implicitHeight: ThemeBridge.indicatorSize
    x: !trailing && !control.text ? control.leftPadding + (control.availableWidth - width) / 2
       : control.mirrored !== trailing ? control.width - control.rightPadding - width : control.leftPadding
    y: control.topPadding + (control.availableHeight - height) / 2
    radius: radio ? width / 2 : form ? ThemeBridge.formCheckRadius : 6
    opacity: control.enabled ? 1 : 0.48
    color: filled && contrast ? form.accent
           : filled ? (control.down || ThemeBridge.highContrast ? ThemeBridge.primary : ThemeBridge.accent)
                  : control.down ? ThemeBridge.choicePressed : "transparent"
    border.width: filled || (control.down && !ThemeBridge.highContrast) ? 0
                : form ? ThemeBridge.formChoiceStroke : 2
    border.color: contrast ? form.border : control.hovered ? ThemeBridge.choiceHover : ThemeBridge.choiceBorder

    Rectangle {
        anchors.fill: parent
        anchors.margins: -4
        visible: mark.control.visualFocus && !mark.trailing
        radius: mark.radius + 4
        color: "transparent"
        border.width: ThemeBridge.focusWidth
        border.color: ThemeBridge.focus
    }

    // 坐标取自主题的中心线，圆头各延伸半个笔宽。文字方向不改变勾号朝向。
    component Stroke: Rectangle {
        required property bool first
        readonly property bool tick: mark.checkState === Qt.Checked
        readonly property point start: tick ? ThemeBridge.formTick[first ? 0 : 1] : ThemeBridge.formDash[0]
        readonly property point end: tick ? ThemeBridge.formTick[first ? 1 : 2] : ThemeBridge.formDash[1]
        readonly property real unit: mark.width / ThemeBridge.formMarkSize
        readonly property real dx: end.x - start.x
        readonly property real dy: end.y - start.y

        visible: !mark.radio && (first ? tick : mark.filled)
        x: mark.form ? (start.x + end.x) * unit / 2 - width / 2
                     : first ? 2.5 : (mark.width - width) / 2 + (tick ? 2 : 0)
        y: mark.form ? (start.y + end.y) * unit / 2 - height / 2
                     : first ? 10.5 : (mark.height - height) / 2
        width: mark.form ? Math.sqrt(dx * dx + dy * dy) * unit + height : first ? 8 : 13
        height: mark.form ? ThemeBridge.formMarkStroke * unit : 2.6
        rotation: mark.form ? Math.atan2(dy, dx) * 180 / Math.PI : first ? 45 : tick ? -48 : 0
        radius: height / 2
        color: mark.symbol
    }
    Stroke { first: true }
    Stroke { first: false }
    Rectangle {
        visible: mark.filled && mark.radio
        width: mark.form ? ThemeBridge.formRadioDot : 9
        height: width
        x: (mark.width - width) / 2
        y: (mark.height - height) / 2
        radius: width / 2
        color: mark.symbol
    }
}
