// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.TabBar {
    id: bar
    padding: ThemeBridge.nativeControls ? 0 : 4
    horizontalPadding: ThemeBridge.nativeControls ? 0 : 7
    spacing: ThemeBridge.nativeControls ? 0 : 4
    background: Rectangle {
        color: ThemeBridge.tabBar
        radius: ThemeBridge.nativeControls ? 0 : ThemeBridge.cardRadius
        border.width: ThemeBridge.nativeControls && !ThemeBridge.highContrast ? 0 : 1
        border.color: ThemeBridge.border
    }
}
