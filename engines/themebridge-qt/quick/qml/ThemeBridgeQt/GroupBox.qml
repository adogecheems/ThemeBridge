// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.GroupBox {
    id: root
    spacing: 8
    label: Basic.Label {
        width: root.width
        text: root.title
        font.weight: Font.DemiBold
        color: root.enabled ? (ThemeBridge.nativeControls ? ThemeBridge.controlText : ThemeBridge.ink) : ThemeBridge.disabled
        elide: Text.ElideRight
    }
    background: Card {
        y: root.topPadding - root.bottomPadding
        height: root.height - y
    }
}
