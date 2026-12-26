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
    palette.text: enabled ? ThemeBridge.text : ThemeBridge.disabled
    palette.placeholderText: ThemeBridge.muted
    palette.highlight: ThemeBridge.selected
    palette.highlightedText: ThemeBridge.selectedText

    background: FieldSurface {
        implicitWidth: 200
        fill: search.enabled ? ThemeBridge.search : ThemeBridge.field
        focused: search.activeFocus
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
