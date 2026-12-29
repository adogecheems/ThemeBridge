// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

// Keep Basic's display and edit roles while using the same field as forms.
Basic.TableViewDelegate {
    id: root
    horizontalPadding: ThemeBridge.largeSpacing
    verticalPadding: 3
    palette.base: ThemeBridge.browse
    palette.alternateBase: ThemeBridge.browseAlternate
    palette.highlight: ThemeBridge.cells.fill(true, false, false)
    palette.highlightedText: ThemeBridge.controlSelectedText
    background: CellSurface {
        control: root
        view: root.tableView
        row: root.row
        column: root.column
        current: root.current
        implicitHeight: ThemeBridge.compactHeight - 6
    }

    TableView.editDelegate: TextField {
        width: parent.width
        height: parent.height
        leftPadding: root.leftPadding
        rightPadding: root.rightPadding
        padding: 2
        font: root.font
        text: root.model.edit ?? root.model.display ?? ""
        focus: true
        Component.onCompleted: selectAll()
        TableView.onCommit: {
            const view = root.tableView
            if (view?.model && !view.model.setData(view.index(root.row, root.column), text, Qt.EditRole))
                console.warn("Table model rejected the edited value")
        }
    }
}
