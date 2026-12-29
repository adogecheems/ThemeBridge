// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.Switch {
    id: root
    padding: 5
    spacing: text ? ThemeBridge.buttonSpacing : 0
    palette.windowText: enabled ? ThemeBridge.controlText : ThemeBridge.disabled

    indicator: SwitchTrack {
        control: root
        position: root.visualPosition
    }
}
