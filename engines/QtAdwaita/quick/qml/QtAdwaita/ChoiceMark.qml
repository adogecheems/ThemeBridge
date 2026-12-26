// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import QtAdwaita.Theme

Rectangle {
    id: mark
    required property T.AbstractButton control
    property bool radio: false
    property bool trailing: false
    property int checkState: control.checked ? Qt.Checked : Qt.Unchecked
    readonly property bool filled: checkState !== Qt.Unchecked

    implicitWidth: Adw.indicatorSize
    implicitHeight: Adw.indicatorSize
    x: !trailing && !control.text ? control.leftPadding + (control.availableWidth - width) / 2
       : control.mirrored !== trailing ? control.width - control.rightPadding - width : control.leftPadding
    y: control.topPadding + (control.availableHeight - height) / 2
    radius: radio ? width / 2 : 6
    opacity: control.enabled ? 1 : 0.48
    color: filled ? (control.down || Adw.highContrast ? Adw.primary : Adw.accent)
                  : control.down ? Adw.pressed : control.hovered ? Adw.hover : "transparent"
    border.width: filled ? 0 : 2
    border.color: control.hovered ? Adw.focus : Adw.border

    Rectangle {
        anchors.fill: parent
        anchors.margins: -4
        visible: mark.control.visualFocus && !mark.trailing
        radius: mark.radius + 4
        color: "transparent"
        border.width: 2
        border.color: Adw.focus
    }

    // Two rounded strokes keep the tick independent of installed fonts.
    Rectangle {
        visible: mark.checkState === Qt.Checked && !mark.radio
        x: 2.5
        y: 10.5
        width: 8
        height: 2.6
        radius: height / 2
        rotation: 45
        color: Adw.accentText
    }
    Rectangle {
        visible: mark.filled
        width: mark.radio ? 9 : 13
        height: mark.radio ? 9 : 2.6
        radius: height / 2
        // The check mark itself always points right, including in RTL layouts.
        x: (mark.width - width) / 2 + (rotation ? 2 : 0)
        y: (mark.height - height) / 2
        rotation: mark.checkState === Qt.Checked && !mark.radio ? -48 : 0
        color: Adw.accentText
    }
}
