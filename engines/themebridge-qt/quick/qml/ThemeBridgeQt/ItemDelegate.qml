// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.ItemDelegate {
    id: root
    leftInset: surface.navigation ? 6 : ThemeBridge.nativeControls ? 0 : 4
    rightInset: leftInset
    topInset: surface.navigation || !ThemeBridge.nativeControls ? 1 : 0
    bottomInset: topInset
    horizontalPadding: surface.navigation && !icon.name && !icon.source.toString() ? 22 : 14
    verticalPadding: ThemeBridge.nativeControls && !surface.navigation ? 2 : 7
    spacing: 8
    icon.width: 16
    icon.height: 16
    palette.text: !enabled ? ThemeBridge.disabled : highlighted || checked ? ThemeBridge.controlSelectedText : ThemeBridge.controlText
    palette.highlightedText: enabled ? ThemeBridge.controlSelectedText : ThemeBridge.disabled
    background: OptionRow {
        id: surface
        control: root
        selected: root.checked || root.highlighted
        implicitHeight: navigation ? ThemeBridge.compactHeight + 2
                        : ThemeBridge.controlHeight + (ThemeBridge.nativeControls ? -8 : 2)
    }
}
