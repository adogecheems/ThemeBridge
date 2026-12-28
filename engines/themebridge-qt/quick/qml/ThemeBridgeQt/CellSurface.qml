// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

Rectangle {
    id: cell
    required property T.ItemDelegate control
    required property TableView view
    required property int row
    required property int column
    required property bool current

    color: control.palette.base
    readonly property bool alternate: !!view?.alternatingRows && row % 2 !== 0
    // A view can keep a current index after losing focus. The keyboard
    // generally focuses TableView itself, not the individual delegate.
    readonly property bool activeCell: current && !!view && view.Window.activeFocusItem === view
    readonly property bool pressed: control.pressed
    property bool pointerCurrent: false
    onPressedChanged: if (pressed) pointerCurrent = !control.visualFocus
    onActiveCellChanged: if (!activeCell) pointerCurrent = false
    onRowChanged: pointerCurrent = false
    onColumnChanged: pointerCurrent = false
    readonly property bool focused: control.visualFocus
        || (activeCell && !pointerCurrent) || (current && ThemeBridge.highContrast)
    readonly property bool pointerOnly: activeCell && pointerCurrent && !control.highlighted
    readonly property bool single: control.highlighted
        ? view?.selectionBehavior !== TableView.SelectRows && view?.selectionBehavior !== TableView.SelectionDisabled
        : control.hovered || control.down || pointerOnly

    // Join the inside edges of a selected or alternating row. Rely on the
    // view's visible columns, not persistent delegate positions after reuse.
    readonly property bool first: column === view?.leftColumn
    readonly property bool last: column === view?.rightColumn
    // A scroll can leave an end cell partly off-screen. Move only the visible
    // paint boundary. The delegate, editor and pointer target keep their size.
    readonly property real cutLeft: first && view?.clip
        ? Math.max(0, view.contentX - control.x - x) : 0
    readonly property real cutRight: last && view?.clip
        ? Math.max(0, control.x + x + width - view.contentX - view.width) : 0
    Rectangle {
        anchors.fill: parent
        anchors.leftMargin: cell.cutLeft
        anchors.rightMargin: cell.cutRight
        anchors.topMargin: 1
        anchors.bottomMargin: 1
        visible: cell.control.highlighted || cell.control.down || cell.control.hovered || cell.pointerOnly || cell.alternate
        color: cell.control.highlighted && !cell.control.down && !cell.control.hovered ? cell.control.palette.highlight
               : cell.control.highlighted || cell.control.hovered || cell.pointerOnly || cell.control.down
                 ? ThemeBridge.cells.fill(cell.control.highlighted, cell.control.hovered || cell.pointerOnly, cell.control.down)
                 : cell.control.palette.alternateBase
        topLeftRadius: cell.single || cell.first ? ThemeBridge.compactRadius : 0
        topRightRadius: cell.single || cell.last ? ThemeBridge.compactRadius : 0
        bottomLeftRadius: topLeftRadius
        bottomRightRadius: topRightRadius
    }

    // Keyboard focus belongs to the cell, independent of the row highlight.
    Rectangle {
        visible: cell.focused || ThemeBridge.highContrast
        anchors.fill: parent
        anchors.margins: 1
        anchors.leftMargin: cell.cutLeft + 1
        anchors.rightMargin: cell.cutRight + 1
        color: "transparent"
        radius: ThemeBridge.compactRadius - 1
        border.width: cell.focused && ThemeBridge.highContrast ? 2 : 1
        border.color: cell.control.highlighted && ThemeBridge.highContrast ? cell.control.palette.highlightedText : ThemeBridge.focus
    }
}
