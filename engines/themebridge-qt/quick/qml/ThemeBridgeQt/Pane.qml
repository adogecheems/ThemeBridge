// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.Pane {
    id: root
    palette.window: ThemeBridge.sidebar
    background: Rectangle {
        // Leave a corner square only where both edges meet the container.
        readonly property bool leftEdge: root.x <= 0
        readonly property bool topEdge: root.y <= 0
        readonly property bool rightEdge: root.x + root.width >= root.parent?.width
        readonly property bool bottomEdge: root.y + root.height >= root.parent?.height
        topLeftRadius: topEdge && leftEdge ? 0 : ThemeBridge.cardRadius
        topRightRadius: topEdge && rightEdge ? 0 : ThemeBridge.cardRadius
        bottomLeftRadius: bottomEdge && leftEdge ? 0 : ThemeBridge.cardRadius
        bottomRightRadius: bottomEdge && rightEdge ? 0 : ThemeBridge.cardRadius
        color: ThemeBridge.sidebar
    }
}
