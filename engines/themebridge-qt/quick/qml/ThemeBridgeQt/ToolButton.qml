// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.ToolButton {
    id: root
    padding: 6
    horizontalPadding: text && display !== Basic.AbstractButton.IconOnly ? 10 : padding
    icon.width: 16
    icon.height: 16
    palette.buttonText: !enabled ? ThemeBridge.disabled : checked || highlighted ? ThemeBridge.selectedText
                        : !ThemeBridge.nativeControls && (hovered || down) ? ThemeBridge.ink : ThemeBridge.text
    palette.highlight: checked || highlighted ? ThemeBridge.selectedText : ThemeBridge.nativeControls ? ThemeBridge.text : ThemeBridge.ink
    background: ButtonSurface {
        control: root
        flat: true
        selected: root.checked || root.highlighted
    }
}
