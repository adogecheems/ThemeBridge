// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.SearchField {
    id: search

    // Keep Basic's clear/search indicators, text editing and IME handling.
    padding: 3
    palette.button: "transparent"
    palette.dark: enabled ? (activeFocus ? ThemeBridge.ink : ThemeBridge.muted) : ThemeBridge.disabled
    palette.text: enabled ? ThemeBridge.controlText : ThemeBridge.disabled
    palette.placeholderText: ThemeBridge.muted
    palette.highlight: search.activeFocus ? ThemeBridge.textSelection : ThemeBridge.retainedSelection
    palette.highlightedText: ThemeBridge.highContrast ? ThemeBridge.accentText
                                                     : enabled ? ThemeBridge.controlText : ThemeBridge.disabled

    // 部分平台松开鼠标后才转移焦点。按下时先显示焦点线，输入事件仍由编辑框处理。
    PointHandler {
        id: pointer
        enabled: ThemeBridge.nativeControls
        acceptedButtons: Qt.LeftButton
        target: null
    }
    background: FieldSurface {
        implicitWidth: 200
        fill: search.enabled ? ThemeBridge.search : ThemeBridge.field
        focused: search.activeFocus || pointer.active
        hovered: search.hovered
    }
    delegate: ItemDelegate {
        required property var model
        required property int index
        width: ListView.view ? ListView.view.width : implicitWidth
        text: model[search.textRole]
        font.weight: index === search.currentIndex ? Font.DemiBold : Font.Normal
        highlighted: index === search.highlightedIndex
        hoverEnabled: search.hoverEnabled
    }
    popup: ChoicePopup { editor: search }
}
