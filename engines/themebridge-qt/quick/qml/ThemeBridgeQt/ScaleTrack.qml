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
        // 表单快照中的颜色为字符串，先转为颜色值，禁用态才可保留原有透明度。
        readonly property color fill: {
            const accent = groove.control.palette.accent
            if (groove.form?.stroke === 2)
                return groove.form.accent
            if (Qt.colorEqual(accent, ThemeBridge.accent))
                return ThemeBridge.highContrast ? ThemeBridge.primary : groove.active ? ThemeBridge.accentHover : ThemeBridge.accent
            return accent
        }
        color: groove.control.enabled ? fill : Qt.tint(groove.control.palette.window, fill.alpha(fill.a * groove.strength))
    }
}
