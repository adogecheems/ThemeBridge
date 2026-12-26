// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

Rectangle {
    required property T.ItemDelegate control
    property bool selected: control.highlighted

    implicitHeight: ThemeBridge.controlHeight + 8
    implicitWidth: 100
    radius: ThemeBridge.radius
    color: selected && ThemeBridge.highContrast ? ThemeBridge.primary
           : control.down || (selected && control.hovered) ? ThemeBridge.pressed
           : selected ? ThemeBridge.selectionOverlay
           : control.hovered ? ThemeBridge.hover : "transparent"
    border.width: control.visualFocus ? 2 : 0
    border.color: selected && ThemeBridge.highContrast ? ThemeBridge.selectedText : ThemeBridge.focus
}
