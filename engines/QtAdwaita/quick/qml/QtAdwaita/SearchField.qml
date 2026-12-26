// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.SearchField {
    id: search

    // Keep Basic's clear/search indicators, text editing and IME handling.
    padding: 3
    palette.button: "transparent"
    palette.dark: enabled ? (activeFocus ? Adw.ink : Adw.muted) : Adw.disabled
    palette.text: enabled ? Adw.text : Adw.disabled
    palette.placeholderText: Adw.muted
    palette.highlight: Adw.selected
    palette.highlightedText: Adw.selectedText

    background: AdwFieldSurface {
        implicitWidth: 200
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
    popup: AdwChoicePopup { editor: search }
}
