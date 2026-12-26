// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import ThemeBridgeQt.Theme

Rectangle {
    required property bool focused
    property bool hovered: false
    property color fill: ThemeBridge.field
    readonly property bool highContrast: ThemeBridge.highContrast

    implicitHeight: ThemeBridge.controlHeight
    radius: ThemeBridge.radius
    color: !focused && hovered && enabled ? ThemeBridge.buttonHover : fill
    border.width: focused ? 2 : highContrast ? 1 : 0
    border.color: focused ? ThemeBridge.fieldFocus : ThemeBridge.text
    opacity: enabled ? 1 : 0.55
}
