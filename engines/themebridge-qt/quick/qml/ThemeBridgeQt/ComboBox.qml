// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.ComboBox {
    id: combo

    padding: 3
    spacing: 4
    palette.dark: !enabled ? ThemeBridge.disabled : !ThemeBridge.nativeControls && (hovered || activeFocus) ? ThemeBridge.ink : ThemeBridge.controlText
    palette.text: enabled ? ThemeBridge.controlText : ThemeBridge.disabled
    palette.highlight: ThemeBridge.selected
    palette.highlightedText: ThemeBridge.controlSelectedText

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
        // 弹出列表沿用行选区。编辑器单独取色，保留应用显式提供的选区色。
        selectionColor: combo.palette.highlight !== ThemeBridge.selected ? combo.palette.highlight
                        : activeFocus ? ThemeBridge.textSelection : ThemeBridge.retainedSelection
        selectedTextColor: combo.palette.highlightedText !== ThemeBridge.controlSelectedText
                           ? combo.palette.highlightedText : ThemeBridge.highContrast ? ThemeBridge.accentText : color
        clip: true
    }

    background: FieldSurface {
        implicitWidth: 140
        focused: combo.visualFocus || (combo.editable && combo.activeFocus)
        color: combo.down ? (combo.flat ? ThemeBridge.pressed : ThemeBridge.buttonPressed)
             : combo.hovered ? (combo.flat ? ThemeBridge.hover : ThemeBridge.buttonHover)
             : combo.flat ? "transparent" : combo.editable ? ThemeBridge.field : ThemeBridge.button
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
    popup: ChoicePopup { editor: combo }
}
