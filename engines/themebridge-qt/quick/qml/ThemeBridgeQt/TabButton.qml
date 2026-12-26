// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.TabButton {
    id: root
    padding: 4
    horizontalPadding: 12
    icon.width: 16
    icon.height: 16
    font.weight: checked ? Font.DemiBold : Font.Normal
    palette.windowText: enabled ? ThemeBridge.selectedText : ThemeBridge.disabled
    palette.brightText: enabled ? ThemeBridge.text : ThemeBridge.disabled
    background: ButtonSurface {
        implicitHeight: ThemeBridge.controlHeight - 2
        control: root
        flat: true
        selectedFill: ThemeBridge.sidebarSelected
    }
}
