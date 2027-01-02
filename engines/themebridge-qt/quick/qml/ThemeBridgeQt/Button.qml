// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.impl
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.Button {
    id: root
    property var _formPaint: null
    readonly property bool _suggested: highlighted || (_formPaint !== null
                        && Basic.DialogButtonBox.buttonRole === Basic.DialogButtonBox.ApplyRole)
    readonly property color _formText: _suggested ? _formPaint?.onAccent ?? ThemeBridge.accentText
                                                   : _formPaint?.text ?? ThemeBridge.controlText
    padding: 5
    horizontalPadding: text && display !== Basic.AbstractButton.IconOnly ? ThemeBridge.buttonPadding + 1 : padding
    spacing: ThemeBridge.buttonSpacing
    icon.width: ThemeBridge.iconSize
    icon.height: ThemeBridge.iconSize
    font.weight: _formPaint ? ThemeBridge.formStrongWeight : Font.DemiBold
    palette.buttonText: enabled ? _formText : ThemeBridge.disabled
    palette.windowText: enabled ? _formText : ThemeBridge.disabled
    palette.brightText: enabled && _formPaint && _suggested ? _formText
                        : !highlighted ? (enabled ? ThemeBridge.controlSelectedText : ThemeBridge.disabled)
                        : enabled ? ThemeBridge.accentText
                        : Qt.tint(ThemeBridge.window, ThemeBridge.accentText.alpha(ThemeBridge.highContrast ? 0.4 : 0.5))
    palette.highlight: ThemeBridge.ink

    FormText {
        parent: root
        original: root.contentItem
        face: root.font
        caption: root.text
        ink: root.checked || root.highlighted ? root.palette.brightText
             : root.flat && !root.down ? (root.visualFocus ? root.palette.highlight : root.palette.windowText)
             : root.palette.buttonText
        managed: !!root._formPaint && original instanceof IconLabel
                 && !root.icon.name && !root.icon.source.toString()
                 && root.display !== Basic.AbstractButton.IconOnly
        availableWidth: original?.width ?? 0
        availableHeight: original?.height ?? 0
    }
    background: ButtonSurface {
        control: root
        form: root._formPaint
        flat: root.flat
        primary: root._suggested
    }
}
