// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

Rectangle {
    required property T.ItemDelegate control
    property bool selected: control.highlighted

    readonly property Layers _themeBridgeLayers: Layers {}
    readonly property bool navigation: ThemeBridge.nativeControls
                                       && (control.palette.window === ThemeBridge.sidebar
                                           || control.palette.window === ThemeBridge.secondarySidebar
                                           || _themeBridgeLayers.sidebarBackground(control))
    readonly property int actionHeight: ThemeBridge.actionHeight + Math.max(0, ThemeBridge.controlHeight - ThemeBridge.compactHeight)
    implicitHeight: navigation ? ThemeBridge.navigationHeight
                    : ThemeBridge.nativeControls ? actionHeight : ThemeBridge.controlHeight + 8
    implicitWidth: 100
    readonly property bool boxed: ThemeBridge.nativeControls && !navigation && !control.leftInset && !control.rightInset
    radius: navigation ? ThemeBridge.compactRadius : boxed ? ThemeBridge.cardRadius - (ThemeBridge.highContrast ? 1 : 0) : ThemeBridge.radius
    topLeftRadius: !boxed || control.y <= 0 ? radius : 0
    topRightRadius: topLeftRadius
    bottomLeftRadius: !boxed || control.y + control.height >= (control.parent?.height ?? 0) ? radius : 0
    bottomRightRadius: bottomLeftRadius
    color: (navigation ? ThemeBridge.navigation : ThemeBridge.rows)
           .fill(selected, control.enabled && control.hovered, control.enabled && control.down)
    // 占满整张卡片时，把一像素焦点移到静态边线外，其余留在行内。
    readonly property bool cardFocus: boxed && ThemeBridge.highContrast && control.visualFocus
                                      && control.x === 0 && control.width === control.parent?.width
                                      && control.y === 0 && control.height === control.parent?.height
                                      && !control.clip && !control.parent?.clip
    border.width: control.visualFocus ? ThemeBridge.focusWidth - (cardFocus ? 1 : 0) : 0
    border.color: navigation && selected && ThemeBridge.highContrast ? ThemeBridge.selectedText : Qt.tint(color, ThemeBridge.focus)
    Rectangle {
        visible: parent.cardFocus
        anchors.fill: parent
        anchors.margins: -2
        radius: ThemeBridge.cardRadius + 1
        color: "transparent"
        border.width: 1
        border.color: ThemeBridge.focus
    }
}
