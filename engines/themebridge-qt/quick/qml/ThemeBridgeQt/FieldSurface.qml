// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

Rectangle {
    required property bool focused
    property var form: null
    property bool hovered: false
    property color fill: ThemeBridge.field
    readonly property bool highContrast: ThemeBridge.highContrast

    readonly property bool compact: {
        for (let item = parent; item; item = item.parent)
            if (item instanceof T.ToolBar)
                return true
        return false
    }
    implicitHeight: compact ? ThemeBridge.compactHeight : ThemeBridge.controlHeight
    radius: form?.radius ?? (compact ? ThemeBridge.compactRadius : ThemeBridge.radius)
    color: form ? form.button : !ThemeBridge.nativeControls && !focused && hovered && enabled ? ThemeBridge.buttonHover : fill
    border.width: focused ? ThemeBridge.focusWidth : form ? (form.stroke > 1 ? form.stroke : 0) : highContrast ? 1 : 0
    border.color: focused ? ThemeBridge.fieldFocus : form?.border ?? ThemeBridge.text
    opacity: enabled ? 1 : 0.55
}
