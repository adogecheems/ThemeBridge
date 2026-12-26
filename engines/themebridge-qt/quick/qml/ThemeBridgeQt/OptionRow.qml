// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

Rectangle {
    required property T.ItemDelegate control
    property bool selected: control.highlighted
    property color selectedFill: ThemeBridge.selected

    implicitHeight: 42
    implicitWidth: 100
    radius: ThemeBridge.radius
    color: selected ? (control.hovered || control.down ? ThemeBridge.selectedHover : selectedFill)
           : control.down ? ThemeBridge.pressed
           : control.hovered ? ThemeBridge.hover : "transparent"
    border.width: control.visualFocus ? 2 : 0
    border.color: selected && ThemeBridge.highContrast ? ThemeBridge.selectedText : ThemeBridge.focus
}
