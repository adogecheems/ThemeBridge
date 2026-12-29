// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

// Both orientations use the header's own model and textRole, including proxy
// models created by syncView. Leave the resize targets at their original size.
T.HeaderViewDelegate {
    id: root
    horizontalPadding: ThemeBridge.largeSpacing
    verticalPadding: 3
    implicitWidth: Math.max(implicitBackgroundWidth + leftInset + rightInset,
                            implicitContentWidth + leftPadding + rightPadding)
    implicitHeight: Math.max(implicitBackgroundHeight + topInset + bottomInset,
                             implicitContentHeight + topPadding + bottomPadding)
    font.weight: orientation === Qt.Horizontal ? Font.DemiBold : Font.Normal
    highlighted: selected
    palette.base: ThemeBridge.browse
    palette.highlight: ThemeBridge.cells.fill(true, false, false)
    palette.highlightedText: ThemeBridge.controlSelectedText

    contentItem: Text {
        text: root.headerView && root.model ? root.model[root.headerView.textRole] ?? "" : ""
        textFormat: Text.PlainText
        font: root.font
        color: root.highlighted ? root.palette.highlightedText
               : root.orientation === Qt.Horizontal ? root.palette.windowText : root.palette.placeholderText
        horizontalAlignment: root.orientation === Qt.Horizontal ? Text.AlignLeft : Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    background: Rectangle {
        id: section
        readonly property bool horizontal: root.orientation === Qt.Horizontal
        implicitWidth: ThemeBridge.compactHeight
        implicitHeight: ThemeBridge.compactHeight - (horizontal ? 2 : 6)
        color: root.palette.base
        Rectangle {
            anchors.fill: parent
            anchors.margins: 2
            radius: ThemeBridge.compactRadius - 2
            color: root.highlighted ? root.palette.highlight : root.down ? ThemeBridge.pressed
                   : root.hovered ? ThemeBridge.hover : "transparent"
            border.width: root.visualFocus ? 2 : 0
            border.color: root.highlighted && ThemeBridge.highContrast ? root.palette.highlightedText : ThemeBridge.focus
        }
        Rectangle {
            width: section.horizontal ? parent.width : 1
            height: section.horizontal ? 1 : parent.height
            x: root.mirrored ? 0 : parent.width - width
            y: parent.height - height
            color: ThemeBridge.border
        }
        Rectangle {
            // Keep column resizing intact without a grid of permanent ticks.
            visible: ThemeBridge.highContrast || root.hovered || root.down
            width: section.horizontal ? 1 : Math.max(0, parent.width - 16)
            height: section.horizontal ? Math.max(0, parent.height - 16) : 1
            x: section.horizontal ? (root.mirrored ? 0 : parent.width - width) : 8
            y: section.horizontal ? 8 : parent.height - height
            color: ThemeBridge.border
        }
    }
}
