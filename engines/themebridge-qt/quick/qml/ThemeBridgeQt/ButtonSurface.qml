// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

Rectangle {
    required property T.AbstractButton control
    property bool flat: false
    property bool primary: false
    property bool selected: control.checked

    implicitHeight: ThemeBridge.controlHeight
    implicitWidth: ThemeBridge.controlHeight
    radius: ThemeBridge.radius
    color: {
        if (primary) {
            if (!control.enabled)
                return ThemeBridge.highContrast ? ThemeBridge.primary : ThemeBridge.accent
            return control.down ? ThemeBridge.primaryPressed : control.hovered ? ThemeBridge.primaryHover : ThemeBridge.primary
        }
        if (!control.enabled)
            return flat ? "transparent" : ThemeBridge.button
        if (selected)
            return !ThemeBridge.highContrast && (control.hovered || control.down) ? ThemeBridge.pressed : ThemeBridge.selectionOverlay
        if (control.down)
            return flat ? ThemeBridge.pressed : ThemeBridge.buttonPressed
        if (control.hovered)
            return flat ? ThemeBridge.hover : ThemeBridge.buttonHover
        return flat ? "transparent" : ThemeBridge.button
    }
    opacity: control.enabled ? 1 : ThemeBridge.highContrast ? 0.4 : 0.5
    border.width: control.visualFocus ? 2 : ThemeBridge.highContrast ? 1 : 0
    border.color: !control.visualFocus ? ThemeBridge.text : selected && ThemeBridge.highContrast ? ThemeBridge.selectedText : ThemeBridge.focus

    Rectangle {
        visible: parent.primary && parent.control.visualFocus
        anchors.fill: parent
        anchors.margins: 3
        radius: Math.max(0, parent.radius - 3)
        color: "transparent"
        border.width: 2
        border.color: ThemeBridge.accentText
    }
    Behavior on color { ColorAnimation { duration: ThemeBridge.duration; easing.type: Easing.OutCubic } }
}
