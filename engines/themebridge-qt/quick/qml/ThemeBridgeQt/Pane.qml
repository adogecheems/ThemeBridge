// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.Pane {
    id: root
    padding: ThemeBridge.contentMargin
    readonly property Layers _themeBridgeLayers: Layers {}
    property bool themeBridgeSecondary: _themeBridgeLayers.secondary(root)
    palette.window: themeBridgeSecondary ? ThemeBridge.secondarySidebar : ThemeBridge.sidebar
    background: Rectangle {
        readonly property bool split: root._themeBridgeLayers.splitPane(root)
        // Leave a corner square only where both edges meet the container.
        readonly property bool leftEdge: root.x <= 0
        readonly property bool topEdge: root.y <= 0
        readonly property bool rightEdge: root.x + root.width >= root.parent?.width
        readonly property bool bottomEdge: root.y + root.height >= root.parent?.height
        topLeftRadius: split || topEdge && leftEdge ? 0 : ThemeBridge.cardRadius
        topRightRadius: split || topEdge && rightEdge ? 0 : ThemeBridge.cardRadius
        bottomLeftRadius: split || bottomEdge && leftEdge ? 0 : ThemeBridge.cardRadius
        bottomRightRadius: split || bottomEdge && rightEdge ? 0 : ThemeBridge.cardRadius
        color: root.palette.window
    }
}
