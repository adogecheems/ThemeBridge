// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.TextField {
    id: field

    padding: 6
    leftPadding: 10
    rightPadding: 10
    palette.text: enabled ? ThemeBridge.text : ThemeBridge.disabled
    palette.placeholderText: ThemeBridge.muted
    palette.highlight: ThemeBridge.selected
    palette.highlightedText: ThemeBridge.selectedText

    background: FieldSurface {
        implicitWidth: 200
        focused: field.activeFocus
        hovered: field.hovered
    }
}
