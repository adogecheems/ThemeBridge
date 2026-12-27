// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import ThemeBridgeQt.Theme

Rectangle {
    color: ThemeBridge.card
    border.width: ThemeBridge.nativeControls && !ThemeBridge.highContrast ? 0 : 1
    border.color: ThemeBridge.border
    CardShadowItem {
        anchors.fill: parent
        anchors.margins: -8
        radius: parent.radius
        visible: !parent.border.width
        z: -1
    }
    radius: ThemeBridge.cardRadius
}
