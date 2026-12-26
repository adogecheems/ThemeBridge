// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

Rectangle {
    id: track
    required property T.AbstractButton control
    required property real position
    property bool trailing: false

    implicitWidth: ThemeBridge.switchWidth
    implicitHeight: ThemeBridge.switchHeight
    x: !trailing && !control.text ? control.leftPadding + (control.availableWidth - width) / 2
       : control.mirrored !== trailing ? control.width - control.rightPadding - width : control.leftPadding
    y: control.topPadding + (control.availableHeight - height) / 2
    radius: height / 2
    color: control.checked ? (ThemeBridge.highContrast ? ThemeBridge.primary : ThemeBridge.accent)
           : control.hovered ? ThemeBridge.hover : ThemeBridge.highContrast ? ThemeBridge.button : ThemeBridge.border
    border.width: control.hovered || ThemeBridge.highContrast ? 1 : 0
    border.color: control.hovered ? ThemeBridge.focus : ThemeBridge.text
    opacity: control.enabled ? 1 : 0.48

    Rectangle {
        anchors.fill: parent
        anchors.margins: -4
        visible: track.control.visualFocus && !track.trailing
        radius: height / 2
        color: "transparent"
        border.width: 2
        border.color: ThemeBridge.focus
    }

    Rectangle {
        width: track.control.down ? height + 4 : height
        height: ThemeBridge.indicatorSize
        radius: height / 2
        x: 3 + track.position * (track.width - width - 6)
        y: 3
        color: !track.control.checked && ThemeBridge.dark && !ThemeBridge.highContrast
               ? Qt.rgba(1, 1, 1, 0.78) : ThemeBridge.accentText
        border.color: "#18000000"
        border.width: 1

        Behavior on x {
            enabled: !track.control.down
            NumberAnimation { duration: ThemeBridge.duration; easing.type: Easing.OutCubic }
        }
    }
}
