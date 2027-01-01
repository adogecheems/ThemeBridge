// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

Basic.Page {
    id: root
    readonly property Layers _themeBridgeLayers: Layers {}
    Loader {
        active: root.footer instanceof T.DialogButtonBox && NavigationInput.layout.version === 1
        sourceComponent: SettingsLayout { page: root }
    }
    background: Rectangle {
        color: root.palette.window === ThemeBridge.sidebar || root.palette.window === ThemeBridge.secondarySidebar
               ? "transparent" : root.palette.window === ThemeBridge.window && root._themeBridgeLayers.splitPane(root)
               ? ThemeBridge.view : root.palette.window
    }
}
