// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.DialogButtonBox {
    id: box
    padding: ThemeBridge.contentMargin
    spacing: ThemeBridge.layoutSpacing
    delegate: Button {
        id: button
        // Qt maintains highlighted for the application's explicit default.
        readonly property bool suggested: _suggested || (!box.defaultButton
            && (Basic.DialogButtonBox.buttonRole === Basic.DialogButtonBox.AcceptRole
                || Basic.DialogButtonBox.buttonRole === Basic.DialogButtonBox.YesRole))
        palette.buttonText: !enabled ? ThemeBridge.disabled
                            : suggested ? _formPaint?.onAccent ?? ThemeBridge.accentText : _formText
        background: ButtonSurface {
            control: button
            form: button._formPaint
            primary: button.suggested
        }
    }
    background: null
}
