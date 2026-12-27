// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

Rectangle {
    required property T.ItemDelegate control
    property bool selected: control.highlighted

    readonly property bool navigation: ThemeBridge.nativeControls
                                       && (control.palette.window === ThemeBridge.sidebar
                                           || control.palette.window === ThemeBridge.secondarySidebar)
    implicitHeight: navigation ? ThemeBridge.compactHeight + 2 : ThemeBridge.controlHeight + 8
    implicitWidth: 100
    readonly property bool boxed: ThemeBridge.nativeControls && !navigation && !control.leftInset && !control.rightInset
    radius: navigation ? ThemeBridge.compactRadius : boxed ? ThemeBridge.cardRadius - (ThemeBridge.highContrast ? 1 : 0) : ThemeBridge.radius
    topLeftRadius: !boxed || control.y <= 0 ? radius : 0
    topRightRadius: topLeftRadius
    bottomLeftRadius: !boxed || control.y + control.height >= (control.parent?.height ?? 0) ? radius : 0
    bottomRightRadius: bottomLeftRadius
    color: (navigation ? ThemeBridge.navigation : ThemeBridge.rows)
           .fill(selected, control.enabled && control.hovered, control.enabled && control.down)
    border.width: control.visualFocus ? 2 : 0
    border.color: selected && ThemeBridge.highContrast ? ThemeBridge.selectedText : Qt.tint(color, ThemeBridge.focus)
}
