// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

Rectangle {
    id: track
    required property T.AbstractButton control
    required property real position
    property bool trailing: false

    implicitWidth: ThemeBridge.switchWidth
    implicitHeight: ThemeBridge.switchHeight
    x: !trailing && !control.text ? control.leftPadding + (control.availableWidth - width) / 2
       : control.mirrored !== trailing ? control.width - control.rightPadding - width : control.leftPadding
    y: control.topPadding + (control.availableHeight - height) / 2
    radius: height / 2
    readonly property real strength: control.enabled ? 1 : ThemeBridge.highContrast ? 0.4 : 0.5
    readonly property color fill: {
        if (ThemeBridge.highContrast)
            return control.checked ? ThemeBridge.primary : ThemeBridge.trough
        if (control.checked)
            return control.down ? ThemeBridge.accentPressed : control.hovered ? ThemeBridge.accentHover : ThemeBridge.accent
        return control.down ? ThemeBridge.troughPressed : control.hovered ? ThemeBridge.troughHover : ThemeBridge.trough
    }
    color: fill.alpha(fill.a * strength)
    border.width: ThemeBridge.highContrast ? 1 : 0
    border.color: ThemeBridge.text.alpha(strength)

    Rectangle {
        anchors.fill: parent
        anchors.margins: -3
        visible: track.control.visualFocus && !track.trailing
        radius: height / 2
        color: "transparent"
        border.width: ThemeBridge.focusWidth
        border.color: ThemeBridge.focus
    }

    Rectangle {
        width: ThemeBridge.indicatorSize
        height: width
        radius: height / 2
        x: y + track.position * (track.width - track.height)
        y: (track.height - height) / 2
        readonly property color fill: track.control.checked || track.control.hovered || track.control.down
                                      ? ThemeBridge.accentText : ThemeBridge.knob
        color: track.control.enabled ? fill : Qt.tint(track.control.palette.window, fill.alpha(track.strength))

        HandleShadow { visible: track.control.enabled && !ThemeBridge.highContrast }

        Behavior on x {
            enabled: !track.control.down && ThemeBridge.switchTransition > 0
            NumberAnimation { duration: ThemeBridge.switchTransition; easing.type: Easing.BezierSpline; easing.bezierCurve: ThemeBridge.buttonEasing }
        }
    }
}
