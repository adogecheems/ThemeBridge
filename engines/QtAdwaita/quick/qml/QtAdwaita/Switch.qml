// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.Switch {
    id: root
    padding: 5
    spacing: text ? 6 : 0
    palette.windowText: enabled ? Adw.text : Adw.disabled

    indicator: SwitchTrack {
        control: root
        position: root.visualPosition
    }
}
