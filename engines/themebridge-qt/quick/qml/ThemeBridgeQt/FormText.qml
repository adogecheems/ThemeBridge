// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import ThemeBridgeQt.Theme

// 保留原控件的测量、焦点与可访问名称。只替换能完整容纳的单行文字图层。
Loader {
    id: overlay
    required property Item original
    required property string caption
    required property font face
    required property color ink
    required property bool managed
    required property real availableWidth
    required property real availableHeight
    property int alignment: Text.AlignHCenter
    property real startX: original?.x ?? 0
    property real startY: original?.y ?? 0
    readonly property bool fits: !!item?.themeBridgePaintedText && item.implicitWidth <= availableWidth
                                  && item.implicitHeight <= availableHeight
    active: managed && !!original && original.visible && !!caption
            && face.weight === ThemeBridge.formStrongWeight && face.family === Qt.application.font.family
            && !face.italic && !face.styleName && caption.length <= 1024
            && !/[\u2028\u2029\u202A-\u202E\u2066-\u2069<>&\t\r\n]/.test(caption)
    visible: fits
    x: startX + (alignment === Text.AlignRight ? availableWidth - width
                 : alignment === Text.AlignHCenter ? Math.floor((availableWidth - width) / 2) : 0)
    y: startY + Math.floor((availableHeight - height) / 2)
    sourceComponent: NavigationText {
        Accessible.ignored: true
        text: overlay.caption
        font: overlay.face
        color: overlay.ink
    }
    Binding {
        target: overlay.original
        when: overlay.fits
        property: "opacity"
        value: 0
    }
}
