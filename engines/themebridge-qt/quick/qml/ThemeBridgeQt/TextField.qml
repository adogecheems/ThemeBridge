// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.TextField {
    id: field

    padding: 6
    leftPadding: 10
    rightPadding: 10
    palette.text: enabled ? ThemeBridge.controlText : ThemeBridge.disabled
    palette.placeholderText: ThemeBridge.muted
    palette.highlight: field.activeFocus ? ThemeBridge.textSelection : ThemeBridge.retainedSelection
    palette.highlightedText: ThemeBridge.highContrast ? ThemeBridge.accentText : field.color

    // 部分平台松开鼠标后才转移焦点。按下时先显示焦点线，输入事件仍由编辑框处理。
    PointHandler {
        id: pointer
        enabled: ThemeBridge.nativeControls
        acceptedButtons: Qt.LeftButton
        target: null
    }
    background: FieldSurface {
        implicitWidth: 200
        focused: field.activeFocus || pointer.active
        hovered: field.hovered
    }
}
