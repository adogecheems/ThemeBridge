// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.Button {
    id: root
    padding: 5
    horizontalPadding: text && display !== Basic.AbstractButton.IconOnly ? 17 : padding
    icon.width: 16
    icon.height: 16
    font.weight: Font.DemiBold
    palette.buttonText: enabled ? ThemeBridge.text : ThemeBridge.disabled
    palette.windowText: enabled ? ThemeBridge.text : ThemeBridge.disabled
    palette.brightText: !enabled ? ThemeBridge.disabled : highlighted ? ThemeBridge.accentText : ThemeBridge.selectedText
    palette.highlight: ThemeBridge.ink

    background: ButtonSurface {
        control: root
        flat: root.flat
        primary: root.highlighted
    }
}
