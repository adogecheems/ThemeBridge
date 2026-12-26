// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.TextField {
    id: field

    padding: 6
    leftPadding: 10
    rightPadding: 10
    palette.text: enabled ? Adw.text : Adw.disabled
    palette.placeholderText: Adw.muted
    palette.highlight: Adw.selected
    palette.highlightedText: Adw.selectedText

    background: AdwFieldSurface {
        implicitWidth: 200
        focused: field.activeFocus
        hovered: field.hovered
    }
}
