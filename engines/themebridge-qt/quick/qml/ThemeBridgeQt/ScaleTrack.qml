// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

Rectangle {
    id: groove
    required property T.Control control
    required property bool horizontal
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
    color: ThemeBridge.track
    opacity: control.enabled ? 1 : 0.48

    Rectangle {
        readonly property real low: Math.min(groove.start, groove.end)
        readonly property real span: Math.abs(groove.end - groove.start)
        x: groove.horizontal ? low * groove.width : 0
        y: groove.horizontal ? 0 : low * groove.height
        width: groove.horizontal ? span * groove.width : groove.width
        height: groove.horizontal ? groove.height : span * groove.height
        radius: 2
        color: ThemeBridge.highContrast && Qt.colorEqual(groove.control.palette.accent, ThemeBridge.accent)
               ? ThemeBridge.primary : groove.control.palette.accent
    }
}
