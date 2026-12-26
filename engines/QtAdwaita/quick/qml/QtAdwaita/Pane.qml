// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.Pane {
    id: root
    background: Rectangle {
        // Leave a corner square only where both edges meet the container.
        readonly property bool leftEdge: root.x <= 0
        readonly property bool topEdge: root.y <= 0
        readonly property bool rightEdge: root.x + root.width >= root.parent?.width
        readonly property bool bottomEdge: root.y + root.height >= root.parent?.height
        topLeftRadius: topEdge && leftEdge ? 0 : Adw.cardRadius
        topRightRadius: topEdge && rightEdge ? 0 : Adw.cardRadius
        bottomLeftRadius: bottomEdge && leftEdge ? 0 : Adw.cardRadius
        bottomRightRadius: bottomEdge && rightEdge ? 0 : Adw.cardRadius
        color: Adw.sidebar
    }
}
