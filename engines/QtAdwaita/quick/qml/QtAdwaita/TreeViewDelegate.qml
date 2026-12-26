// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

// Retain the built-in disclosure indicator, depth and mirroring.
Basic.TreeViewDelegate {
    id: root
    required property int column
    implicitHeight: Math.max(Adw.controlHeight - 6, implicitContentHeight + 6)
    indicator.height: root.height
    leftMargin: 6
    rightMargin: 6
    palette.highlight: Adw.selected
    palette.highlightedText: Adw.selectedText
    palette.windowText: !enabled ? Adw.disabled : highlighted ? Adw.selectedText : Adw.text
    background: AdwCellSurface {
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
