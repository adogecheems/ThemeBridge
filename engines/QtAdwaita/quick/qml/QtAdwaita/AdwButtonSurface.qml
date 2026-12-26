// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import QtAdwaita.Theme

Rectangle {
    required property T.AbstractButton control
    property bool flat: false
    property bool primary: false
    property bool selected: control.checked
    property color selectedFill: Adw.selected

    implicitHeight: Adw.controlHeight
    implicitWidth: Adw.controlHeight
    radius: Adw.radius
    color: {
        if (!control.enabled)
            return flat ? "transparent" : Adw.button
        if (primary) {
            if (control.down)
                return Qt.darker(Adw.primary, 1.22)
            return control.hovered ? Qt.darker(Adw.primary, 1.10) : Adw.primary
        }
        if (selected)
            return control.hovered || control.down ? Adw.selectedHover : selectedFill
        if (control.down)
            return Adw.pressed
        if (control.hovered)
            return Adw.hover
        return flat ? "transparent" : Adw.button
    }
    opacity: control.enabled ? 1 : 0.55
    border.width: control.visualFocus ? 2 : Adw.highContrast ? 1 : 0
    border.color: !control.visualFocus ? Adw.text : selected && Adw.highContrast ? Adw.selectedText : Adw.focus

    Rectangle {
        visible: parent.primary && parent.control.visualFocus
        anchors.fill: parent
        anchors.margins: 3
        radius: Math.max(0, parent.radius - 3)
        color: "transparent"
        border.width: 2
        border.color: Adw.accentText
    }
    Behavior on color { ColorAnimation { duration: Adw.duration; easing.type: Easing.OutCubic } }
}
