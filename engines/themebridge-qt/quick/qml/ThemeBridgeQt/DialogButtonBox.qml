// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.DialogButtonBox {
    id: box
    padding: 12
    spacing: 8
    delegate: Button {
        id: button
        // Qt maintains highlighted for the application's explicit default.
        readonly property bool suggested: highlighted || (!box.defaultButton
            && (Basic.DialogButtonBox.buttonRole === Basic.DialogButtonBox.AcceptRole
                || Basic.DialogButtonBox.buttonRole === Basic.DialogButtonBox.YesRole))
        palette.buttonText: !enabled ? ThemeBridge.disabled : suggested ? ThemeBridge.accentText : ThemeBridge.controlText
        background: ButtonSurface {
            control: button
            primary: button.suggested
        }
    }
    background: null
}
