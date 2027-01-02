// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

// Retain the built-in disclosure indicator, depth and mirroring.
Basic.TreeViewDelegate {
    id: root
    required property int column
    implicitHeight: Math.max(ThemeBridge.compactHeight, implicitContentHeight + ThemeBridge.mediumSpacing)
    indicator.height: root.height
    spacing: ThemeBridge.smallSpacing
    indentation: ThemeBridge.indicatorSize
    indicator.implicitWidth: indentation
    leftMargin: ThemeBridge.mediumSpacing
    rightMargin: ThemeBridge.mediumSpacing
    palette.base: ThemeBridge.browse
    palette.alternateBase: ThemeBridge.browseAlternate
    palette.highlight: ThemeBridge.cells.fill(true, false, false)
    palette.highlightedText: ThemeBridge.controlSelectedText
    palette.windowText: !enabled ? ThemeBridge.disabled : highlighted ? ThemeBridge.controlSelectedText : ThemeBridge.controlText
    background: CellSurface {
        control: root
        view: root.treeView
        row: root.row
        column: root.column
        current: root.current
    }

    TableView.editDelegate: TextField {
        // Do not cover the disclosure indicator or another column.
        readonly property real indent: !root.isTreeNode || !root.indicator ? 0
            : root.mirrored ? root.width - root.indicator.x : root.indicator.x + root.indicator.width
        x: root.mirrored ? 0 : indent
        width: Math.max(0, root.width - indent)
        height: parent.height
        leftPadding: 6
        rightPadding: 6
        padding: 2
        font: root.font
        readonly property var cellIndex: root.treeView.index(root.row, root.column)
        readonly property int role: root.treeView.model.data(cellIndex, Qt.EditRole) === undefined
                                    ? Qt.DisplayRole : Qt.EditRole
        text: root.treeView.model.data(cellIndex, role) ?? ""
        focus: true
        Component.onCompleted: selectAll()
        TableView.onCommit: root.treeView.model.setData(cellIndex, text, role)
    }
}
