// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.TabBar {
    id: bar
    padding: 4
    horizontalPadding: 7
    spacing: 4
    background: Rectangle {
        color: ThemeBridge.sidebar
        radius: ThemeBridge.cardRadius
        border.color: ThemeBridge.border
    }
}
