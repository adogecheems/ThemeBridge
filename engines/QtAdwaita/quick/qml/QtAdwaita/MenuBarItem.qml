// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.MenuBarItem {
    id: root
    padding: 4
    leftPadding: 11
    rightPadding: 11
    icon.width: 16
    icon.height: 16
    palette.buttonText: !enabled ? Adw.disabled : highlighted ? Adw.selectedText : Adw.text
    background: AdwButtonSurface {
        control: root
        implicitHeight: Adw.controlHeight - 4
        flat: true
        selected: root.highlighted
    }
}
