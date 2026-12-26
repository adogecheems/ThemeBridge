// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic

// ComboBox and SearchField both own their delegate model and keyboard selection.
Basic.Popup {
    id: popup
    required property var editor

    y: editor.height + 4
    width: editor.width
    padding: 5
    margins: 6
    font: editor.font
    palette: editor.palette
    height: Math.min(implicitHeight, 360, Math.max(0, editor.Window.height - topMargin - bottomMargin))

    background: AdwPopover {}
    contentItem: ListView {
        implicitHeight: contentHeight
        clip: true
        model: popup.editor.delegateModel
        currentIndex: popup.editor.highlightedIndex
        highlightMoveDuration: 0
        Basic.ScrollIndicator.vertical: ScrollIndicator {}
    }
}
