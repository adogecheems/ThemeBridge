// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import QtAdwaita.Theme

Rectangle {
    id: track
    required property T.AbstractButton control
    required property real position
    property bool trailing: false

    implicitWidth: Adw.switchWidth
    implicitHeight: Adw.switchHeight
    x: !trailing && !control.text ? control.leftPadding + (control.availableWidth - width) / 2
       : control.mirrored !== trailing ? control.width - control.rightPadding - width : control.leftPadding
    y: control.topPadding + (control.availableHeight - height) / 2
    radius: height / 2
    color: control.checked ? (Adw.highContrast ? Adw.primary : Adw.accent)
           : control.hovered ? Adw.hover : Adw.highContrast ? Adw.button : Adw.border
    border.width: control.hovered || Adw.highContrast ? 1 : 0
    border.color: control.hovered ? Adw.focus : Adw.text
    opacity: control.enabled ? 1 : 0.48

    Rectangle {
        anchors.fill: parent
        anchors.margins: -4
        visible: track.control.visualFocus && !track.trailing
        radius: height / 2
        color: "transparent"
        border.width: 2
        border.color: Adw.focus
    }

    Rectangle {
        width: track.control.down ? height + 4 : height
        height: Adw.indicatorSize
        radius: height / 2
        x: 3 + track.position * (track.width - width - 6)
        y: 3
        color: !track.control.checked && Adw.dark && !Adw.highContrast
               ? Qt.rgba(1, 1, 1, 0.78) : Adw.accentText
        border.color: "#18000000"
        border.width: 1

        Behavior on x {
            enabled: !track.control.down
            NumberAnimation { duration: Adw.duration; easing.type: Easing.OutCubic }
        }
    }
}
