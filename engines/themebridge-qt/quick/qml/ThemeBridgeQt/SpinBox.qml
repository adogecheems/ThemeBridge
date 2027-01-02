// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.SpinBox {
    id: spin
    property var _formPaint: null

    // Put both steppers at the trailing edge, as in a GTK spin button.
    readonly property int stepHeight: surface.compact ? ThemeBridge.compactHeight : ThemeBridge.controlHeight
    readonly property int edge: _formPaint ? 0 : 2
    readonly property int inset: _formPaint ? NavigationInput.layout.buttonSpacing : 0
    readonly property real stepperWidth: up.implicitIndicatorWidth + down.implicitIndicatorWidth
    leftPadding: inset + (mirrored ? stepperWidth : 0)
    rightPadding: inset + (mirrored ? 0 : stepperWidth)

    contentItem: Basic.TextField {
        background: null
        padding: 5
        leftPadding: spin._formPaint ? 0 : padding + 4
        rightPadding: spin._formPaint ? 0 : padding
        text: spin.displayText
        font: spin.font
        color: spin.enabled ? spin._formPaint?.text ?? ThemeBridge.controlText : ThemeBridge.disabled
        horizontalAlignment: !spin._formPaint ? TextInput.AlignHCenter
                             : spin.mirrored ? TextInput.AlignRight : TextInput.AlignLeft
        selectionColor: activeFocus ? ThemeBridge.textSelection : ThemeBridge.retainedSelection
        selectedTextColor: ThemeBridge.highContrast ? ThemeBridge.accentText : color
        readOnly: !spin.editable
        validator: spin.validator
        inputMethodHints: spin.inputMethodHints
        clip: true
    }

    component Stepper: Rectangle {
        id: stepper
        required property bool increment
        readonly property bool pressed: increment ? spin.up.pressed : spin.down.pressed
        readonly property bool hovered: increment ? spin.up.hovered : spin.down.hovered
        readonly property bool onLeft: increment && spin.mirrored
        readonly property bool onRight: increment && !spin.mirrored

        // 两个按钮的实际命中区与分隔线共用同一宽度。旧快照仍按原高度推导。
        implicitWidth: !spin._formPaint ? spin.stepHeight - 2
                       : NavigationInput.layout.spinStepWidth
                         ?? Math.max(ThemeBridge.iconSize, spin.height - 2 * NavigationInput.layout.buttonPaddingY)
        implicitHeight: spin.stepHeight - 2
        height: spin.height - 2 * spin.edge
        y: spin.edge
        topLeftRadius: onLeft ? surface.radius - spin.edge : 0
        bottomLeftRadius: topLeftRadius
        topRightRadius: onRight ? surface.radius - spin.edge : 0
        bottomRightRadius: topRightRadius
        color: {
            if ((!pressed && !hovered) || !enabled) return "transparent"
            if (spin._formPaint)
                return Qt.alpha(spin._formPaint.text, pressed ? 0.16 : 0.08)
            return pressed ? ThemeBridge.pressed : ThemeBridge.hover
        }

        Rectangle {
            x: spin.mirrored ? parent.width - width : 0
            width: spin._formPaint?.stroke ?? 1
            height: spin._formPaint ? parent.height : Math.max(0, parent.height - 10)
            anchors.verticalCenter: parent.verticalCenter
            color: spin._formPaint?.border ?? ThemeBridge.border
        }
        Rectangle {
            anchors.centerIn: parent
            width: 12
            height: 2
            radius: 1
            color: enabled ? spin._formPaint?.text ?? ThemeBridge.controlText : ThemeBridge.disabled
            Rectangle {
                anchors.centerIn: parent
                width: parent.height
                height: parent.width
                color: parent.color
                radius: 1
                visible: stepper.increment
            }
        }
    }

    up.indicator: Stepper {
        increment: true
        x: spin.mirrored ? spin.edge : spin.width - width - spin.edge
    }
    down.indicator: Stepper {
        increment: false
        x: spin.mirrored ? spin.edge + spin.up.implicitIndicatorWidth
                         : spin.width - spin.up.implicitIndicatorWidth - width - spin.edge
    }
    background: FieldSurface {
        form: spin._formPaint
        id: surface
        implicitWidth: 42 + spin.stepperWidth
        focused: spin.activeFocus
    }
}
