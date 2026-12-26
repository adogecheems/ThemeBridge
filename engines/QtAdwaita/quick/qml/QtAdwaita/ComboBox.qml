// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.ComboBox {
    id: combo

    padding: 3
    spacing: 4
    palette.dark: !enabled ? Adw.disabled : hovered || activeFocus ? Adw.ink : Adw.text
    palette.text: enabled ? Adw.text : Adw.disabled
    palette.highlight: Adw.selected
    palette.highlightedText: Adw.selectedText

    // Reserve the same trailing space as the Widgets drop-down button.
    indicator: Item {
        implicitWidth: 26
        implicitHeight: 16
        x: combo.mirrored ? combo.padding : combo.width - width - combo.padding
        y: combo.topPadding + (combo.availableHeight - height) / 2
        Rectangle {
            x: 6.5
            y: 7
            width: 8.5
            height: 2
            radius: 1
            rotation: 45
            color: combo.palette.dark
        }
        Rectangle {
            x: 11
            y: 7
            width: 8.5
            height: 2
            radius: 1
            rotation: -45
            color: combo.palette.dark
        }
    }

    contentItem: Basic.TextField {
        background: null
        padding: 0
        leftPadding: combo.mirrored ? 0 : 8
        rightPadding: combo.mirrored ? 8 : 0
        font: combo.font
        text: combo.editable ? combo.editText : combo.displayText
        enabled: combo.editable
        autoScroll: combo.editable
        readOnly: combo.down
        validator: combo.validator
        inputMethodHints: combo.inputMethodHints
        selectByMouse: combo.selectTextByMouse
        color: combo.palette.text
        selectionColor: combo.palette.highlight
        selectedTextColor: combo.palette.highlightedText
        clip: true
    }

    background: AdwFieldSurface {
        implicitWidth: 140
        focused: combo.visualFocus || (combo.editable && combo.activeFocus)
        color: combo.down ? Adw.pressed : combo.hovered ? Adw.hover
             : combo.flat ? "transparent" : combo.editable ? Adw.field : Adw.button
    }

    delegate: ItemDelegate {
        required property int index
        required property var model
        width: ListView.view ? ListView.view.width : implicitWidth
        text: model[combo.textRole]
        font.weight: index === combo.currentIndex ? Font.DemiBold : Font.Normal
        highlighted: index === combo.highlightedIndex
        hoverEnabled: combo.hoverEnabled
    }
    popup: AdwChoicePopup { editor: combo }
}
