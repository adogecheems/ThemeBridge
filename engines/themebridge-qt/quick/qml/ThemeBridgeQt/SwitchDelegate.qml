// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.SwitchDelegate {
    id: root
    leftInset: surface.navigation ? ThemeBridge.navigationInset : 0
    rightInset: leftInset
    topInset: surface.navigation ? ThemeBridge.navigationGap / 2 : 0
    bottomInset: topInset
    horizontalPadding: surface.navigation ? ThemeBridge.navigationPadding + ThemeBridge.navigationInset : ThemeBridge.actionPadding
    verticalPadding: surface.navigation ? ThemeBridge.smallSpacing : ThemeBridge.largeSpacing
    spacing: surface.navigation ? ThemeBridge.navigationSpacing : ThemeBridge.actionSpacing
    icon.width: ThemeBridge.iconSize
    icon.height: ThemeBridge.iconSize
    palette.text: !enabled ? ThemeBridge.disabled : highlighted ? ThemeBridge.controlSelectedText : ThemeBridge.controlText

    indicator: SwitchTrack {
        control: root
        position: root.visualPosition
        trailing: true
    }
    background: OptionRow { id: surface; control: root }
}
