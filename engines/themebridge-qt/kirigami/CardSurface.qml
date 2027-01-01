// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import ThemeBridgeQt.Theme

Rectangle {
    id: surface
    required property Item original
    required property QtObject theme
    readonly property Item card: original.parent
    parent: card
    x: original.x
    y: original.y
    width: original.width
    height: original.height
    z: original.z
    radius: original.radius
    color: original.color
    visible: theme.nativeControls && card && card.background === original
             && original.borderWidth === 1 && original.visible && original.color.a === 1
    border.width: theme.highContrast ? 1 : 0
    border.color: theme.border

    // 默认背景同时绘制边线、投影和下移的矩形。复用原控件的颜色反馈和几何，
    // 只在默认表面可见时替换其合成结果。自绘背景与半透明卡片沿用原样。
    Binding {
        when: surface.visible
        target: surface.original
        property: "opacity"
        value: 0
    }
    CardShadowItem {
        anchors.fill: parent
        anchors.margins: -8
        z: -1
        radius: surface.radius
        visible: !surface.theme.highContrast
    }
}
