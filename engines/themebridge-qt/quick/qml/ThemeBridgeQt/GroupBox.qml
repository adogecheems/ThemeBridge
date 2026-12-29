// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.GroupBox {
    id: root
    padding: ThemeBridge.contentMargin
    spacing: ThemeBridge.largeSpacing
    topPadding: padding + (implicitLabelWidth > 0 ? implicitLabelHeight + spacing : 0)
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
