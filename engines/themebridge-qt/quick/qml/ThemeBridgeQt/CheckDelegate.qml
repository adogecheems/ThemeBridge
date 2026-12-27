// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.CheckDelegate {
    id: root
    horizontalPadding: 12
    verticalPadding: 8
    spacing: 8
    icon.width: 16
    icon.height: 16
    palette.text: !enabled ? ThemeBridge.disabled : highlighted ? ThemeBridge.controlSelectedText : ThemeBridge.controlText

    indicator: ChoiceMark {
        control: root
        checkState: root.checkState
        trailing: true
    }
    background: OptionRow { control: root }
}
