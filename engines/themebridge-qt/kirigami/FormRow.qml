// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import QtQuick.Layouts
import org.kde.kirigami as K

Rectangle {
    id: surface
    required property Item original
    required property QtObject theme
    readonly property T.ItemDelegate row: original.control
    readonly property bool active: row && row.background === original && theme.nativeControls
    parent: row
    anchors.fill: parent
    visible: active && original.visible
    z: original.z
    color: active ? theme.rows.fill(false, row.enabled && row.hovered, row.enabled && row.down)
                  : "transparent"
    topLeftRadius: original._topRadius
    topRightRadius: topLeftRadius
    bottomLeftRadius: original._bottomRadius
    bottomRightRadius: bottomLeftRadius

    Rectangle {
        anchors.fill: parent
        anchors.margins: -Math.floor(surface.theme.focusWidth / 2)
        visible: surface.active && surface.row.visualFocus
        color: "transparent"
        topLeftRadius: surface.topLeftRadius
        topRightRadius: topLeftRadius
        bottomLeftRadius: surface.bottomLeftRadius
        bottomRightRadius: bottomLeftRadius
        border.width: surface.theme.focusWidth
        border.color: surface.theme.focus
    }

    Binding {
        when: surface.active
        target: surface.original
        property: "color"
        value: "transparent"
    }

    // Addons 的前缀在内部行布局中。跳过用户的 leading、trailing 和其他自绘控件。
    function adjustPrefix(item: Item) {
        if (!item || item === row.leading || item === row.trailing)
            return
        if (item instanceof K.Icon) {
            if (item.Layout.rightMargin === K.Units.largeSpacing) {
                item.Layout.rightMargin = theme.actionSpacing
                if (item.implicitWidth === K.Units.iconSizes.smallMedium && item.implicitHeight === item.implicitWidth) {
                    item.Layout.preferredWidth = theme.iconSize
                    item.Layout.preferredHeight = theme.iconSize
                }
            }
        } else if (item instanceof T.CheckBox || item instanceof T.RadioButton) {
            if (item.Layout.rightMargin === K.Units.largeSpacing) {
                item.Layout.preferredWidth = theme.indicatorSize + theme.mediumSpacing
                item.Layout.rightMargin = theme.actionSpacing
            }
        } else if (item instanceof RowLayout || item instanceof ColumnLayout) {
            for (const child of item.children)
                adjustPrefix(child)
        }
    }

    Component.onCompleted: {
        if (!active)
            return
        const defaults = K.Units.smallSpacing + K.Units.largeSpacing
        if (row.horizontalPadding === defaults)
            row.horizontalPadding = theme.actionPadding
        if (row.verticalPadding === defaults && row.Layout.minimumHeight <= 0
                && row.Layout.preferredHeight < 0) {
            row.Layout.minimumHeight = Qt.binding(() =>
                Math.max(row.implicitHeight, theme.actionHeight + theme.controlHeight - theme.compactHeight))
        }
        adjustPrefix(row.contentItem)
    }
}
