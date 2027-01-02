// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

Rectangle {
    id: groove
    required property T.Control control
    property var form: null
    required property bool horizontal
    required property bool pressed
    readonly property bool active: control.enabled && (control.hovered || pressed)
    required property real start
    required property real end
    required property real handleSize

    // Endpoints follow the centers of the handles even when the span is tiny.
    implicitWidth: horizontal ? 200 : 4
    implicitHeight: horizontal ? 4 : 200
    width: horizontal ? Math.max(0, control.availableWidth - handleSize) : implicitWidth
    height: horizontal ? implicitHeight : Math.max(0, control.availableHeight - handleSize)
    x: control.leftPadding + (control.availableWidth - width) / 2
    y: control.topPadding + (control.availableHeight - height) / 2
    radius: 2
    readonly property real strength: control.enabled ? 1 : ThemeBridge.highContrast ? 0.4 : 0.5
    color: control.enabled && form ? form.border
           : active && !ThemeBridge.highContrast ? ThemeBridge.troughHover
           : ThemeBridge.trough.alpha(ThemeBridge.trough.a * strength)

    Rectangle {
        readonly property real low: Math.min(groove.start, groove.end)
        readonly property real span: Math.abs(groove.end - groove.start)
        x: groove.horizontal ? low * groove.width : 0
        y: groove.horizontal ? 0 : low * groove.height
        width: groove.horizontal ? span * groove.width : groove.width
        height: groove.horizontal ? groove.height : span * groove.height
        radius: 2
        color: {
            let accent = groove.control.palette.accent
            if (groove.form?.stroke === 2)
                accent = groove.form.accent
            else if (Qt.colorEqual(accent, ThemeBridge.accent))
                accent = ThemeBridge.highContrast ? ThemeBridge.primary : groove.active ? ThemeBridge.accentHover : ThemeBridge.accent
            return groove.control.enabled ? accent : Qt.tint(groove.control.palette.window, accent.alpha(accent.a * groove.strength))
        }
    }
}
