// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.MenuBar {
    id: root
    readonly property Layers _themeBridgeLayers: Layers {}
    property bool themeBridgeFlat: _themeBridgeLayers.flatBar(root)
    spacing: 2
    delegate: MenuBarItem {}
    background: Rectangle { color: root.themeBridgeFlat ? "transparent" : ThemeBridge.bar }
}
