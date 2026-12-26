// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.TabButton {
    id: root
    padding: 4
    horizontalPadding: 12
    icon.width: 16
    icon.height: 16
    font.weight: checked ? Font.DemiBold : Font.Normal
    palette.windowText: enabled ? Adw.selectedText : Adw.disabled
    palette.brightText: enabled ? Adw.text : Adw.disabled
    background: AdwButtonSurface {
        implicitHeight: Adw.controlHeight - 2
        control: root
        flat: true
        selectedFill: Adw.sidebarSelected
    }
}
