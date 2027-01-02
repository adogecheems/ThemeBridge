// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

Rectangle {
    id: knob
    required property T.Control control
    required property bool horizontal
    required property real position
    required property bool pressed
    required property bool hovered
    property bool focused: control.visualFocus
    property var form: null
    readonly property bool contrastHandle: horizontal && control.enabled && form?.stroke === 2
    readonly property color rimColor: contrastHandle ? form.border
                                      : Qt.rgba(0, 0, 6 / 255, ThemeBridge.highContrast ? 0.35 : 0.1)

    implicitWidth: ThemeBridge.indicatorSize
    implicitHeight: ThemeBridge.indicatorSize
    x: control.leftPadding + (horizontal ? position : 0.5) * (control.availableWidth - width)
    y: control.topPadding + (horizontal ? 0.5 : position) * (control.availableHeight - height)
    radius: width / 2
    // 禁用时保持手柄不透明，避免露出下方的双色轨道。
    color: !control.enabled ? Qt.tint(control.palette.window, ThemeBridge.knob.alpha(ThemeBridge.highContrast ? 0.4 : 0.5))
           : contrastHandle ? form.onAccent
           : pressed || hovered ? ThemeBridge.accentText : ThemeBridge.knob

    HandleShadow { visible: knob.control.enabled && !knob.contrastHandle && !ThemeBridge.highContrast }

    // 描边放在手柄外侧，保持完整的填充直径。
    Rectangle {
        anchors.fill: parent
        anchors.margins: -1
        z: -0.5
        radius: width / 2
        color: "transparent"
        opacity: knob.control.enabled ? 1 : ThemeBridge.highContrast ? 0.4 : 0.5
        border.width: 1
        border.color: knob.rimColor
    }

    Rectangle {
        visible: knob.focused
        anchors.fill: parent
        anchors.margins: -2
        radius: width / 2
        color: "transparent"
        border.width: ThemeBridge.focusWidth
        border.color: ThemeBridge.focus
    }
}
