// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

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
    palette.text: !enabled ? ThemeBridge.disabled : highlighted || checked ? ThemeBridge.selectedText : ThemeBridge.text
    palette.highlightedText: enabled ? ThemeBridge.selectedText : ThemeBridge.disabled
    background: OptionRow {
        control: root
        selected: root.checked || root.highlighted
        selectedFill: ThemeBridge.sidebarSelected
        implicitHeight: 36
    }
}
