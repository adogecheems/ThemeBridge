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

    // 只给选中的受管复选框分配绘制项。镜像布局仍沿用相同的勾号方向。
    Loader {
        anchors.fill: parent
        active: !!mark.form && mark.filled && !mark.radio
        sourceComponent: ChoiceMarkItem {
            ink: mark.symbol
            partial: mark.checkState === Qt.PartiallyChecked
            Accessible.ignored: true
        }
    }

    Rectangle {
        visible: !mark.form && mark.checkState === Qt.Checked && !mark.radio
        x: 2.5
        y: 10.5
        width: 8
        height: 2.6
        radius: height / 2
        rotation: 45
        color: mark.symbol
    }
    Rectangle {
        visible: mark.filled && (mark.radio || !mark.form)
        width: mark.radio ? (mark.form ? ThemeBridge.formRadioDot : 9) : 13
        height: mark.radio ? width : 2.6
        radius: height / 2
        x: (mark.width - width) / 2 + (rotation ? 2 : 0)
        y: (mark.height - height) / 2
        rotation: mark.checkState === Qt.Checked && !mark.radio ? -48 : 0
        color: mark.symbol
    }
}
