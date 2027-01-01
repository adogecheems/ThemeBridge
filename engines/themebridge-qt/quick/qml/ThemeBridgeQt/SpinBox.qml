// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.SpinBox {
    id: spin

    // Put both steppers at the trailing edge, as in a GTK spin button.
    readonly property int stepHeight: surface.compact ? ThemeBridge.compactHeight : ThemeBridge.controlHeight
    readonly property real stepperWidth: up.implicitIndicatorWidth + down.implicitIndicatorWidth
    leftPadding: mirrored ? stepperWidth : 0
    rightPadding: mirrored ? 0 : stepperWidth

    contentItem: Basic.TextField {
        background: null
        padding: 5
        text: spin.displayText
        font: spin.font
        color: spin.enabled ? ThemeBridge.controlText : ThemeBridge.disabled
        horizontalAlignment: TextInput.AlignHCenter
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

        implicitWidth: spin.stepHeight - 2
        implicitHeight: spin.stepHeight - 2
        height: spin.height - 4
        y: 2
        topLeftRadius: onLeft ? surface.radius - 2 : 0
        bottomLeftRadius: topLeftRadius
        topRightRadius: onRight ? surface.radius - 2 : 0
        bottomRightRadius: topRightRadius
        color: pressed ? ThemeBridge.pressed : hovered && enabled ? ThemeBridge.hover : "transparent"

        Rectangle {
            x: spin.mirrored ? parent.width - width : 0
            width: 1
            height: Math.max(0, parent.height - 10)
            anchors.verticalCenter: parent.verticalCenter
            color: ThemeBridge.border
        }
        Rectangle {
            anchors.centerIn: parent
            width: 12
            height: 2
            radius: 1
            color: enabled ? ThemeBridge.controlText : ThemeBridge.disabled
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
        x: spin.mirrored ? 2 : spin.width - width - 2
    }
    down.indicator: Stepper {
        increment: false
        x: spin.mirrored ? 2 + spin.up.implicitIndicatorWidth
                         : spin.width - spin.up.implicitIndicatorWidth - width - 2
    }
    background: FieldSurface {
        id: surface
        implicitWidth: 42 + spin.stepperWidth
        focused: spin.activeFocus
    }
}
