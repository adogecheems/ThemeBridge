// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.SwitchDelegate {
    id: root
    horizontalPadding: 12
    verticalPadding: 8
    spacing: 8
    icon.width: 16
    icon.height: 16
    palette.text: !enabled ? Adw.disabled : highlighted ? Adw.selectedText : Adw.text

    indicator: SwitchTrack {
        control: root
        position: root.visualPosition
        trailing: true
    }
    background: OptionRow { control: root }
}
