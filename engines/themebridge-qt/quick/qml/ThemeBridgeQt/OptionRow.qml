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
    // 用相同委托放入卡片时保留卡片反馈，普通列表沿用 Widgets 列表的悬停色。
    readonly property bool plainList: {
        const view = control.ListView.view
        if (!view || navigation)
            return false
        for (let ancestor = view.parent; ancestor; ancestor = ancestor.parent) {
            if (ancestor instanceof T.Frame || ancestor instanceof T.GroupBox)
                return false
        }
        return true
    }
    color: plainList && !selected && control.enabled && control.hovered && !control.down
           ? ThemeBridge.listHover : (navigation ? ThemeBridge.navigation : ThemeBridge.rows)
           .fill(selected, control.enabled && control.hovered, control.enabled && control.down)
    // 卡片焦点覆盖静态边线。行上下各保留一像素，左右外扩到卡片之外。
    readonly property bool fullCard: boxed && ThemeBridge.highContrast
                                      && control.parent?.parent instanceof T.Frame
                                      && control.x === 0 && control.width === control.parent?.width
                                      && control.y === 0 && control.height === control.parent?.height
                                      && !control.clip && !control.parent?.clip
    border.width: control.visualFocus && !fullCard ? ThemeBridge.focusWidth : 0
    border.color: navigation && selected && ThemeBridge.highContrast ? ThemeBridge.selectedText : Qt.tint(color, ThemeBridge.focus)
    Loader {
        active: parent.fullCard
        anchors.fill: parent
        anchors.margins: -2
        anchors.topMargin: -1
        anchors.bottomMargin: -1
        readonly property color rowFill: Qt.tint(ThemeBridge.card, parent.color)
        sourceComponent: Rectangle {
            color: "transparent"
            radius: ThemeBridge.cardRadius
            border.width: control.visualFocus ? ThemeBridge.focusWidth : 0
            border.color: Qt.alpha(ThemeBridge.ink, 0.8)
            CardShadowItem {
                z: -2
                anchors.fill: parent
                anchors.margins: -7
                radius: ThemeBridge.cardRadius
                contrastWindow: ThemeBridge.window
            }
            Rectangle {
                z: -1
                anchors.fill: parent
                anchors.margins: 1
                radius: ThemeBridge.cardRadius - 1
                color: parent.parent.rowFill
            }
        }
    }
}
