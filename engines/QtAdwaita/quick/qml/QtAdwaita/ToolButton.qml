// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.ToolButton {
    id: root
    padding: 6
    horizontalPadding: text && display !== Basic.AbstractButton.IconOnly ? 10 : padding
    icon.width: 16
    icon.height: 16
    palette.buttonText: !enabled ? Adw.disabled : checked || highlighted ? Adw.selectedText
                        : hovered || down ? Adw.ink : Adw.text
    palette.highlight: checked || highlighted ? Adw.selectedText : Adw.ink
    background: AdwButtonSurface {
        control: root
        flat: true
        selected: root.checked || root.highlighted
    }
}
