// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import ThemeBridgeQt.Theme

CardShadowItem {
    id: shadow
    required property Item original
    required property QtObject theme
    readonly property Item frame: original.parent
    readonly property Item card: frame?.parent ?? null
    readonly property bool active: theme.nativeControls && card && card._background === original
    parent: original
    anchors.fill: parent
    anchors.margins: -8
    z: -1
    radius: original.radius
    visible: active && !theme.highContrast

    // 只替换默认表单边线和阴影，保留应用背景色、卡片最大宽度及窄窗贴边规则。
    Binding {
        when: shadow.active
        target: shadow.original.shadow
        property: "size"
        value: 0
    }
    Binding {
        when: shadow.active
        target: shadow.card
        property: "_borderWidth"
        value: shadow.theme.highContrast ? 1 : 0
    }
    Binding {
        when: shadow.active && shadow.theme.highContrast
        target: shadow.original.border
        property: "color"
        value: shadow.theme.border
    }
}
