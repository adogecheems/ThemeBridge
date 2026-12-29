// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.ToolButton {
    id: root
    padding: ThemeBridge.toolbarSpacing
    horizontalPadding: text && display !== Basic.AbstractButton.IconOnly ? 10 : padding
    spacing: ThemeBridge.buttonSpacing
    icon.width: ThemeBridge.iconSize
    icon.height: ThemeBridge.iconSize
    palette.buttonText: !enabled ? ThemeBridge.disabled : checked || highlighted ? ThemeBridge.controlSelectedText
                        : !ThemeBridge.nativeControls && (hovered || down) ? ThemeBridge.ink : ThemeBridge.controlText
    palette.highlight: checked || highlighted ? ThemeBridge.controlSelectedText : ThemeBridge.nativeControls ? ThemeBridge.controlText : ThemeBridge.ink
    background: ButtonSurface {
        control: root
        flat: true
        selected: root.checked || root.highlighted
    }
}
