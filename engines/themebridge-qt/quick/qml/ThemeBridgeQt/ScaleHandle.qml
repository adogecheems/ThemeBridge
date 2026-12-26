// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

Rectangle {
    id: knob
    required property T.Control control
    required property bool horizontal
    required property real position
    required property bool pressed
    required property bool hovered
    property bool focused: control.visualFocus

    implicitWidth: ThemeBridge.indicatorSize
    implicitHeight: ThemeBridge.indicatorSize
    x: control.leftPadding + (horizontal ? position : 0.5) * (control.availableWidth - width)
    y: control.topPadding + (horizontal ? 0.5 : position) * (control.availableHeight - height)
    radius: width / 2
    color: pressed ? ThemeBridge.selected : "white"
    border.width: 1
    border.color: hovered || pressed ? ThemeBridge.focus : "#40000000"
    opacity: control.enabled ? 1 : 0.65

    Rectangle {
        visible: knob.focused
        anchors.fill: parent
        anchors.margins: -4
        radius: width / 2
        color: "transparent"
        border.width: 2
        border.color: ThemeBridge.focus
    }
}
