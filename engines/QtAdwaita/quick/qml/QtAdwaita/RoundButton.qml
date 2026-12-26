// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.RoundButton {
    id: root
    padding: 5
    horizontalPadding: text.length > 1 && display !== Basic.AbstractButton.IconOnly ? 17 : padding
    icon.width: 16
    icon.height: 16
    font.weight: Font.DemiBold
    palette.buttonText: enabled ? Adw.text : Adw.disabled
    palette.windowText: enabled ? Adw.text : Adw.disabled
    palette.brightText: !enabled ? Adw.disabled : highlighted ? Adw.accentText : Adw.selectedText
    palette.highlight: Adw.ink

    background: AdwButtonSurface {
        control: root
        flat: root.flat
        radius: root.radius
        primary: root.highlighted
    }
}
