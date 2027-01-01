// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.impl
import QtQuick.Layouts
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

// 委托自身仍负责焦点顺序、无障碍名称、抓取和点击。所有外距都在命中区之外。
Rectangle {
    id: row
    required property T.ItemDelegate control
    // Loader 销毁时要先撤回 Binding，恢复宿主的常量与绑定。
    property bool managed: true
    Component.onDestruction: managed = false
    readonly property bool stacked: control.display === T.AbstractButton.TextUnderIcon
    readonly property var definition: stacked ? NavigationInput.profile.vertical : NavigationInput.profile.horizontal
    readonly property var sizes: definition.values
    readonly property int outer: sizes.margin + sizes.inset
    readonly property int safe: Math.max(sizes.stroke, sizes.focusInset + sizes.focusWidth)
    readonly property int px: Math.max(safe, sizes.paddingX)
    readonly property int py: Math.max(safe, sizes.paddingY)
    readonly property int offset: sizes.iconSize + sizes.gap
    readonly property bool first: control._navigationGroup[0] === control
    readonly property bool last: control._navigationGroup[control._navigationGroup.length - 1] === control
    readonly property Item pane: control.parent?.parent instanceof T.Pane
                                 && control.parent.parent.contentItem === control.parent
                                 ? control.parent.parent : null

    readonly property bool inactive: !control.Window.active
    readonly property bool focused: !inactive && control.enabled && control.activeFocus
                                    && NavigationInput.keyboard
    readonly property string selector: {
        const flags = []
        if (control.highlighted || control.checked) flags.push("selected")
        if (!control.enabled) flags.push("disabled")
        if (inactive) flags.push("inactive")
        if (control.enabled && !inactive) {
            if (control.down) flags.push("pressed")
            else if (control.hovered) flags.push("hover")
            if (focused) flags.push("focus")
        }
        return flags.join("+") || "normal"
    }
    readonly property var paint: definition.states[selector]
    color: paint.fill
    radius: Math.min(sizes.radius, Math.floor(Math.min(width, height) / 2))
    border.width: sizes.stroke
    border.color: paint.border
    clip: true

    // 按原文量取自然宽度。收窄时由 Qt 排版器断行并反馈实际高度。
    function request(textWidth: real): real {
        const inner = stacked ? Math.max(sizes.iconSize, textWidth) : offset + textWidth
        return Math.max(sizes.minWidth, 2 * px + Math.ceil(inner))
    }
    readonly property bool shaped: line.implicitWidth > 0 && line.implicitHeight > 0
    readonly property bool single: shaped && line.implicitWidth <= label.width && label.lineCount === 1
    readonly property real textHeight: single ? line.implicitHeight : label.height
    implicitWidth: request(shaped ? line.implicitWidth : label.implicitWidth)
    implicitHeight: Math.max(sizes.minHeight, 2 * py + (stacked
                             ? offset + row.textHeight : Math.max(sizes.iconSize, row.textHeight)))
    Binding { when: row.managed; target: row.control; property: "implicitWidth"; value: row.implicitWidth }
    Binding { when: row.managed; target: row.control; property: "implicitHeight"; value: row.implicitHeight }
    Binding { when: row.managed; target: row.control.contentItem; property: "visible"; value: false }
    Binding { when: row.managed; target: row.control.background; property: "visible"; value: false }
    Binding { when: row.managed; target: row.control.Layout; property: "minimumWidth"; value: row.request(NavigationInput.minimumAdvance(label.text, label.font)) }
    // 图标在上时以自然宽度并排。保留应用显式指定的首选宽度和窄窗收缩。
    Binding {
        target: row.control.Layout
        property: "fillWidth"
        when: row.managed && row.stacked
        value: false
    }
    Binding {
        target: row.control.parent.Layout
        property: "fillWidth"
        when: row.managed && row.first && row.stacked && row.control.parent.parent instanceof ColumnLayout
        value: false
    }
    // 一个布局仅由首项设置容器参数。Loader 卸载时恢复原绑定。
    Binding { target: row.pane; property: "padding"; when: row.managed && row.first && !!row.pane; value: 0 }
    Binding { target: row.control.parent; property: "spacing"; when: row.managed && row.first; value: row.sizes.rowGap }
    Binding { when: row.managed; target: row.control.Layout; property: "topMargin"; value: row.first || row.stacked ? row.outer : 0 }
    Binding { when: row.managed; target: row.control.Layout; property: "bottomMargin"; value: row.last || row.stacked ? row.outer : 0 }
    Binding { when: row.managed; target: row.control.Layout; property: "leftMargin"; value: row.first || !row.stacked ? row.outer : 0 }
    Binding { when: row.managed; target: row.control.Layout; property: "rightMargin"; value: row.last || !row.stacked ? row.outer : 0 }

    IconImage {
        width: row.sizes.iconSize
        height: width
        sourceSize.width: width
        sourceSize.height: height
        x: row.stacked ? Math.floor((row.width - width) / 2)
                       : row.control.mirrored ? row.width - row.px - width : row.px
        y: Math.floor((row.height - (row.stacked ? row.offset + row.textHeight : height)) / 2)
        name: row.control.icon.name
        source: row.control.icon.source
        color: row.paint.icon ?? row.paint.text
    }
    Text {
        id: label
        text: row.control.text
        textFormat: Text.PlainText
        font: row.control.font
        visible: !row.single
        color: row.paint.text
        wrapMode: Text.WordWrap
        horizontalAlignment: row.stacked ? Text.AlignHCenter
                              : row.control.mirrored ? Text.AlignRight : Text.AlignLeft
        x: row.px + (row.stacked || row.control.mirrored ? 0 : row.offset)
        y: Math.floor((row.height - row.textHeight + (row.stacked ? row.offset : 0)) / 2)
        width: Math.max(0, row.width - 2 * row.px - (row.stacked ? 0 : row.offset))
    }
    // 窄窗需要折行、应用自定义排版或宿主缺少字库接口时由原生 Text 接手。
    NavigationText {
        id: line
        visible: row.single
        Accessible.ignored: true
        text: NavigationInput.layout.version === 2 ? label.text : ""
        font: row.control.font
        color: row.paint.text
        x: label.x + (row.stacked ? Math.floor((label.width - width) / 2)
                                  : row.control.mirrored ? label.width - width : 0)
        y: label.y
    }
    Rectangle {
        anchors.fill: parent
        anchors.margins: row.sizes.focusInset
        visible: row.focused
        color: "transparent"
        border.width: row.sizes.focusWidth
        border.color: row.paint.focus
        radius: Math.max(0, row.radius - row.sizes.focusInset)
    }
}
