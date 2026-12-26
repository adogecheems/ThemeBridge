// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtAdwaita.Theme

Rectangle {
    required property bool focused
    property bool hovered: false
    readonly property bool highContrast: Adw.highContrast

    implicitHeight: Adw.controlHeight
    radius: Adw.radius
    color: !focused && hovered && enabled ? Adw.hover : Adw.field
    border.width: focused ? 2 : highContrast ? 1 : 0
    border.color: focused ? Adw.fieldFocus : Adw.text
    opacity: enabled ? 1 : 0.55
}
