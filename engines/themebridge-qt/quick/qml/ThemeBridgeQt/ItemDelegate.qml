// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.ItemDelegate {
    id: root
    leftInset: surface.navigation ? ThemeBridge.navigationInset : ThemeBridge.nativeControls ? 0 : ThemeBridge.smallSpacing
    rightInset: leftInset
    topInset: surface.navigation ? ThemeBridge.navigationGap / 2 : !ThemeBridge.nativeControls ? 1 : 0
    bottomInset: topInset
    readonly property bool hasGraphic: !!icon.name || !!icon.source.toString()
    horizontalPadding: surface.navigation ? ThemeBridge.navigationPadding
                       + (hasGraphic ? ThemeBridge.navigationInset : ThemeBridge.navigationSpacing) : ThemeBridge.actionPadding
    verticalPadding: ThemeBridge.nativeControls && !surface.navigation ? 2 : 7
    spacing: surface.navigation ? ThemeBridge.navigationSpacing : ThemeBridge.actionSpacing
    icon.width: ThemeBridge.iconSize
    icon.height: ThemeBridge.iconSize
    palette.text: !enabled ? ThemeBridge.disabled : highlighted || checked ? ThemeBridge.controlSelectedText : ThemeBridge.controlText
    palette.highlightedText: enabled ? ThemeBridge.controlSelectedText : ThemeBridge.disabled
    background: OptionRow {
        id: surface
        control: root
        selected: root.checked || root.highlighted
        implicitHeight: navigation ? ThemeBridge.navigationHeight
                        : ThemeBridge.nativeControls && root.hasGraphic ? actionHeight
                        : ThemeBridge.controlHeight + (ThemeBridge.nativeControls ? -8 : 2)
    }
}
