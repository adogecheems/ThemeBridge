// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.TabButton {
    id: root
    padding: ThemeBridge.smallSpacing
    horizontalPadding: ThemeBridge.contentMargin
    spacing: ThemeBridge.buttonSpacing
    icon.width: ThemeBridge.iconSize
    icon.height: ThemeBridge.iconSize
    readonly property bool embedded: (Basic.TabBar.tabBar as TabBar)?.themeBridgeFlat ?? false
    font.weight: checked && !embedded ? Font.DemiBold : Font.Normal
    palette.windowText: enabled ? ThemeBridge.controlSelectedText : ThemeBridge.disabled
    palette.brightText: enabled ? ThemeBridge.controlText : ThemeBridge.disabled
    background: ButtonSurface {
        implicitHeight: ThemeBridge.compactHeight + (ThemeBridge.nativeControls ? 3 : -2)
        radius: ThemeBridge.nativeControls ? 0 : ThemeBridge.compactRadius
        Rectangle {
            visible: root.checked && ThemeBridge.nativeControls && !ThemeBridge.highContrast
            width: parent.width
            height: 4
            y: root.Basic.TabBar.position === Basic.TabBar.Header ? parent.height - height : 0
            color: ThemeBridge.accent
        }
        control: root
        flat: true
    }
}
