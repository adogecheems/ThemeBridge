// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import QtAdwaita.Theme

Rectangle {
    required property T.ItemDelegate control
    property bool selected: control.highlighted
    property color selectedFill: Adw.selected

    implicitHeight: 42
    implicitWidth: 100
    radius: Adw.radius
    color: selected ? (control.hovered || control.down ? Adw.selectedHover : selectedFill)
           : control.down ? Adw.pressed
           : control.hovered ? Adw.hover : "transparent"
    border.width: control.visualFocus ? 2 : 0
    border.color: selected && Adw.highContrast ? Adw.selectedText : Adw.focus
}
