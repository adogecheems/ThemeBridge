// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.RoundButton {
    id: root
    padding: 5
    horizontalPadding: text.length > 1 && display !== Basic.AbstractButton.IconOnly ? 17 : padding
    icon.width: 16
    icon.height: 16
    font.weight: Font.DemiBold
    palette.buttonText: enabled ? ThemeBridge.controlText : ThemeBridge.disabled
    palette.windowText: enabled ? ThemeBridge.controlText : ThemeBridge.disabled
    palette.brightText: !highlighted ? (enabled ? ThemeBridge.controlSelectedText : ThemeBridge.disabled)
                        : enabled ? ThemeBridge.accentText
                        : Qt.tint(ThemeBridge.window, ThemeBridge.accentText.alpha(ThemeBridge.highContrast ? 0.4 : 0.5))
    palette.highlight: ThemeBridge.ink

    background: ButtonSurface {
        control: root
        flat: root.flat
        radius: root.radius
        primary: root.highlighted
    }
}
