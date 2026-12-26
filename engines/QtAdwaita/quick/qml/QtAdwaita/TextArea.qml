// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.TextArea {
    id: area

    padding: 10
    palette.text: enabled ? Adw.text : Adw.disabled
    palette.placeholderText: Adw.muted
    palette.highlight: Adw.selected
    palette.highlightedText: Adw.selectedText

    background: AdwFieldSurface {
        focused: area.activeFocus
        color: Adw.view
        border.width: focused ? 2 : 1
        border.color: focused ? Adw.fieldFocus : highContrast ? Adw.text : Adw.border
    }
}
