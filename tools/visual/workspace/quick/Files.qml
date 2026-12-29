// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs as Dialogs

ColumnLayout {
    id: root
    property var records: workspaceData.files
    property string folder: "home"
    property string selected: ""
    property string editing: ""
    property string error: ""
    property string chosen: ""
    readonly property string dialog: chooser.visible ? "chooser" : ""
    readonly property var rows: records.filter(r => r.parent === folder)
    readonly property var values: ({view: grid.checked ? "grid" : "list", choosing: chooser.visible,
                                    error: error, chosen: chosen, folder: folder, files: records})
    function update(key, changes) {
        records = records.map(r => r.id === key ? Object.assign({}, r, changes) : r)
    }
    function open(record) {
        error = record.kind === "locked" ? "denied" : ""
        if (record.kind === "folder") folder = record.id
        else if (!error) chosen = record.name
    }

    ToolBar {
        Layout.fillWidth: true
        RowLayout {
            anchors.fill: parent
            ToolButton {
                objectName: "tb:breadcrumb"
                icon.name: "user-home-symbolic"
                text: "主目录"
                onClicked: {
                    root.folder = "home"
                    root.error = ""
                }
            }
            Label {
                visible: root.folder !== "home"
                text: " / " + (root.records.find(r => r.id === root.folder)?.name ?? "")
            }
            Item { Layout.fillWidth: true }
            ToolButton {
                id: list
                objectName: "tb:fileList"
                icon.name: "view-list-symbolic"
                text: "列表"
                checkable: true
                checked: true
                autoExclusive: true
            }
            ToolButton {
                id: grid
                objectName: "tb:grid"
                icon.name: "view-grid-symbolic"
                text: "网格"
                checkable: true
                autoExclusive: true
            }
            ToolButton {
                id: choose
                objectName: "tb:choose"
                text: "选择文件"
                icon.name: "document-open-symbolic"
                onClicked: chooser.open()
            }
        }
    }
    Label {
        Layout.fillWidth: true
        text: root.error ? workspaceData.errors.denied : root.chosen
        visible: !!text
        objectName: root.error ? "tb:denied" : ""
        elide: Text.ElideMiddle
    }
    CheckBox {
        id: tree
        objectName: "tb:tree"
        text: "目录及子项"
        tristate: true
        checkState: root.records.every(r => r.checked) ? Qt.Checked
                  : root.records.some(r => r.checked) ? Qt.PartiallyChecked : Qt.Unchecked
        nextCheckState: () => checkState === Qt.Checked ? Qt.Unchecked : Qt.Checked
        onClicked: root.records = root.records.map(r => Object.assign({}, r, {checked: checked}))
    }
    SplitView {
        Layout.fillWidth: true
        Layout.fillHeight: true
        orientation: Qt.Vertical
        ScrollView {
            id: scroll
            SplitView.fillHeight: true
            SplitView.minimumHeight: tree.implicitHeight
            contentWidth: availableWidth
            ScrollBar.vertical: ScrollBar { objectName: "tb:scrollbar" }
            GridLayout {
                width: scroll.availableWidth
                columns: grid.checked ? (width < workspaceData.window.breakpoint ? 2 : 3) : 1
                Repeater {
                    model: root.rows
                    RowLayout {
                        id: tile
                        required property var modelData
                        Layout.fillWidth: true
                        Layout.preferredWidth: scroll.availableWidth / parent.columns
                        Layout.minimumWidth: check.implicitWidth
                        CheckBox {
                            id: check
                            objectName: "tb:fileCheck." + tile.modelData.id
                            checked: tile.modelData.checked
                            onToggled: root.update(tile.modelData.id, {checked: checked})
                        }
                        ItemDelegate {
                            id: item
                            objectName: "tb:file." + tile.modelData.id
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            visible: root.editing !== tile.modelData.id
                            text: tile.modelData.name
                            icon.name: ({folder: "folder-symbolic", text: "text-x-generic-symbolic",
                                         image: "image-x-generic-symbolic", document: "x-office-document-symbolic",
                                         locked: "changes-prevent-symbolic"})[tile.modelData.kind]
                            display: grid.checked ? AbstractButton.TextUnderIcon : AbstractButton.TextBesideIcon
                            highlighted: root.selected === tile.modelData.id
                            readonly property bool rowSelected: highlighted
                            onClicked: {
                                root.selected = tile.modelData.id
                                forceActiveFocus(Qt.MouseFocusReason)
                            }
                            onDoubleClicked: root.open(tile.modelData)
                            Keys.onReturnPressed: root.open(tile.modelData)
                            Keys.onPressed: event => {
                                if (event.key === Qt.Key_F2) {
                                    root.editing = tile.modelData.id
                                    event.accepted = true
                                }
                            }
                            TapHandler {
                                acceptedButtons: Qt.RightButton
                                onTapped: renameMenu.popup()
                            }
                            Menu {
                                id: renameMenu
                                popupType: Popup.Item
                                MenuItem {
                                    text: "重命名"
                                    onTriggered: root.editing = tile.modelData.id
                                }
                            }
                            DragHandler {
                                id: drag
                                enabled: !["folder", "locked"].includes(tile.modelData.kind)
                                target: null
                                onActiveChanged: {
                                    if (active) {
                                        ghost.key = tile.modelData.id
                                        ghost.text = tile.modelData.name
                                        ghost.Drag.active = true
                                    } else {
                                        ghost.Drag.drop()
                                    }
                                }
                                onCentroidChanged: {
                                    if (active) {
                                        const pos = item.mapToItem(ghost.parent, centroid.position)
                                        ghost.x = pos.x
                                        ghost.y = pos.y
                                    }
                                }
                            }
                            DropArea {
                                anchors.fill: parent
                                enabled: tile.modelData.kind === "folder"
                                onDropped: event => {
                                    const key = event.source.key
                                    event.acceptProposedAction()
                                    Qt.callLater(() => root.update(key, {parent: tile.modelData.id}))
                                }
                            }
                        }
                        TextField {
                            objectName: "tb:rename"
                            visible: root.editing === tile.modelData.id
                            text: tile.modelData.name
                            Layout.fillWidth: true
                            onVisibleChanged: if (visible) {
                                forceActiveFocus()
                                selectAll()
                            }
                            onAccepted: if (text.trim()) {
                                root.editing = ""
                                root.update(tile.modelData.id, {name: text.trim()})
                            }
                            Keys.onEscapePressed: root.editing = ""
                        }
                    }
                }
            }
        }
        Frame {
            SplitView.preferredHeight: implicitHeight
            SplitView.minimumHeight: implicitHeight
            contentItem: Label {
                text: root.records.find(r => r.id === root.selected)?.name ?? "选择文件查看名称，按 F2 重命名"
                wrapMode: Text.Wrap
            }
        }
    }
    property Label dragLabel: Label {
        id: ghost
        property string key
        parent: root.Overlay.overlay
        visible: Drag.active
        Drag.source: ghost
    }
    Dialogs.FileDialog {
        id: chooser
        title: "选择文件"
        options: Dialogs.FileDialog.DontUseNativeDialog
        currentFolder: workspaceFiles
        onAccepted: {
            root.chosen = selectedFile.toString()
            choose.forceActiveFocus()
        }
        onRejected: choose.forceActiveFocus()
    }
}
