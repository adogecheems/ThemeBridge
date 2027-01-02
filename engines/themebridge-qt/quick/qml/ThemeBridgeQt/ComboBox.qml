// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.ComboBox {
    id: combo
    property var _formPaint: null

    Binding {
        target: combo
        when: !!combo._formPaint && !combo.editable
        property: "font.weight"
        value: ThemeBridge.formStrongWeight
    }
    padding: 3
    spacing: 4
    palette.dark: !enabled ? ThemeBridge.disabled : _formPaint ? _formPaint.text : !ThemeBridge.nativeControls && (hovered || activeFocus) ? ThemeBridge.ink : ThemeBridge.controlText
    palette.text: enabled ? _formPaint?.text ?? ThemeBridge.controlText : ThemeBridge.disabled
    palette.highlight: ThemeBridge.selected
    palette.highlightedText: ThemeBridge.controlSelectedText

    // Reserve the same trailing space as the Widgets drop-down button.
    indicator: Item {
        id: arrow
        // 受管表单在尾部留出两个按钮内距，箭头两段各跨四个逻辑像素。
        readonly property real half: combo._formPaint
            ? Math.min(combo.height / 2, combo.width / 4, NavigationInput.layout.buttonPadding) : 16
        implicitWidth: combo._formPaint ? Math.max(0, 2 * (half - combo.padding)) : 26
        implicitHeight: 16
        x: combo.mirrored ? combo.padding : combo.width - width - combo.padding
        y: combo.topPadding + (combo.availableHeight - height) / 2
        Rectangle {
            x: combo._formPaint ? (arrow.width - width) / 2 - 2 : 6.5
            y: (arrow.height - height) / 2
            width: combo._formPaint ? Math.sqrt(32) + height : 8.5
            height: combo._formPaint ? 1.8 : 2
            radius: height / 2
            rotation: 45
            color: combo.palette.dark
        }
        Rectangle {
            x: combo._formPaint ? (arrow.width - width) / 2 + 2 : 11
            y: (arrow.height - height) / 2
            width: combo._formPaint ? Math.sqrt(32) + height : 8.5
            height: combo._formPaint ? 1.8 : 2
            radius: height / 2
            rotation: -45
            color: combo.palette.dark
        }
    }

    contentItem: Basic.TextField {
        id: editor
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

    FormText {
        parent: combo
        original: editor
        caption: combo.displayText
        face: combo.font
        ink: combo.palette.text
        managed: !!combo._formPaint && !combo.editable && combo.contentItem === editor
        startX: editor ? editor.x + editor.leftPadding : 0
        availableWidth: editor ? editor.width - editor.leftPadding - editor.rightPadding : 0
        availableHeight: editor ? editor.height - editor.topPadding - editor.bottomPadding : 0
        startY: editor ? editor.y + editor.topPadding : 0
        alignment: combo.mirrored ? Text.AlignRight : Text.AlignLeft
    }
    background: FieldSurface {
        form: combo._formPaint
        implicitWidth: 140
        focused: combo.visualFocus || (combo.editable && combo.activeFocus)
        color: combo._formPaint ? combo.down || combo.hovered
                  ? Qt.tint(combo._formPaint.button, Qt.alpha(combo._formPaint.text, combo.down ? 0.16 : 0.08))
                  : combo._formPaint.button
             : combo.down ? (combo.flat ? ThemeBridge.pressed : ThemeBridge.buttonPressed)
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
