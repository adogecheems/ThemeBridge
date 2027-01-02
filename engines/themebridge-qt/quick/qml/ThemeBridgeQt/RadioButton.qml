// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.RadioButton {
    id: root
    property var _formPaint: null
    padding: 5
    spacing: text ? ThemeBridge.buttonSpacing : 0
    palette.windowText: enabled ? ThemeBridge.controlText : ThemeBridge.disabled

    indicator: ChoiceMark {
        control: root
        form: root._formPaint
        radio: true
    }
}
