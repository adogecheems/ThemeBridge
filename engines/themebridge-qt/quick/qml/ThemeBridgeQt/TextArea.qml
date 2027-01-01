// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.TextArea {
    id: area

    padding: 10
    palette.text: enabled ? ThemeBridge.controlText : ThemeBridge.disabled
    palette.placeholderText: ThemeBridge.muted
    palette.highlight: area.activeFocus ? ThemeBridge.textSelection : ThemeBridge.retainedSelection
    palette.highlightedText: ThemeBridge.highContrast ? ThemeBridge.accentText : area.color

    background: FieldSurface {
        focused: area.activeFocus
        color: ThemeBridge.view
        border.width: focused ? ThemeBridge.focusWidth : 1
        border.color: focused ? ThemeBridge.fieldFocus : highContrast ? ThemeBridge.text : ThemeBridge.border
    }
}
