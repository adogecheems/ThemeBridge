// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.ItemDelegate {
    id: root
    leftInset: 4
    rightInset: 4
    topInset: 1
    bottomInset: 1
    horizontalPadding: 14
    verticalPadding: 7
    spacing: 8
    icon.width: 16
    icon.height: 16
    palette.text: !enabled ? Adw.disabled : highlighted || checked ? Adw.selectedText : Adw.text
    palette.highlightedText: enabled ? Adw.selectedText : Adw.disabled
    background: OptionRow {
        control: root
        selected: root.checked || root.highlighted
        selectedFill: Adw.sidebarSelected
        implicitHeight: 36
    }
}
