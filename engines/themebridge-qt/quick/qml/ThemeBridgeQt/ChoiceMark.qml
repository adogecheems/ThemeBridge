// SPDX-License-Identifier: GPL-3.0-or-later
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

    // 圆头笔画用中心线的中点定位，勾号不随文字方向镜像。
    Rectangle {
        visible: mark.checkState === Qt.Checked && !mark.radio
        x: mark.form ? 6.5 - width / 2 : 2.5
        y: mark.form ? 12 - height / 2 : 10.5
        width: mark.form ? Math.sqrt(32) + height : 8
        height: mark.form ? 2.5 : 2.6
        radius: height / 2
        rotation: 45
        color: mark.symbol
    }
    Rectangle {
        visible: mark.filled
        width: mark.radio ? (mark.form ? ThemeBridge.formRadioDot : 9)
                          : !mark.form ? 13 : (rotation ? Math.sqrt(7 * 7 + 7.5 * 7.5) : 10) + height
        height: mark.radio ? width : mark.form ? 2.5 : 2.6
        radius: height / 2
        x: (mark.width - width) / 2 + (rotation ? 2 : 0)
        y: (mark.height - height) / 2 + (rotation && mark.form ? 0.25 : 0)
        rotation: mark.checkState !== Qt.Checked || mark.radio ? 0
                  : mark.form ? -Math.atan2(7.5, 7) * 180 / Math.PI : -48
        color: mark.symbol
    }
}
