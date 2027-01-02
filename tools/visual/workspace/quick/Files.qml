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
    readonly property var checks: checkStates()
    readonly property var vertical: scroll.ScrollBar.vertical
    function byId(field) {
        const values = {}
        for (const record of records) values[record.id] = record[field]
        return values
    }
    function checkStates() {
        const states = {}
        function visit(key, checked) {
            const children = root.records.filter(r => r.parent === key)
            const parts = children.map(r => visit(r.id, r.checked))
            states[key] = !parts.length ? (checked ? Qt.Checked : Qt.Unchecked)
                        : parts.every(s => s === Qt.Checked) ? Qt.Checked
                        : parts.every(s => s === Qt.Unchecked) ? Qt.Unchecked : Qt.PartiallyChecked
            return states[key]
        }
        visit("home", false)
        return states
    }
    function toggle(key) {
        const selected = checks[key] !== Qt.Checked
        const parents = byId("parent")
        records = records.map(r => {
            let current = r.id
            while (current && current !== key) current = parents[current]
            return current === key ? Object.assign({}, r, {checked: selected}) : r
        })
    }
    readonly property var values: ({view: grid.checked ? "grid" : "list", choosing: chooser.visible,
                                    error: error, chosen: chosen, folder: folder, files: records,
                                    fileSelection: selected, fileChecks: checks,
                                    fileDragging: ghost.Drag.active ? ghost.key : "",
                                    fileNames: byId("name"), fileParents: byId("parent"),
                                    fileScroll: vertical && vertical.size < 1 ? vertical.position / (1 - vertical.size) : 0,
                                    fileThumb: vertical ? vertical.visualPosition + vertical.visualSize / 2 : 0})
    function update(key, changes) {
        records = records.map(r => r.id === key ? Object.assign({}, r, changes) : r)
    }
    function open(record) {
        error = record.kind === "locked" ? "denied" : ""
        if (record.kind === "folder") { folder = record.id; selected = "" }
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
                    root.selected = ""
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
    SplitView {
        Layout.fillWidth: true
        Layout.fillHeight: true
        TreeView {
            model: directoryModel
            clip: true
            SplitView.preferredWidth: contentWidth
            Component.onCompleted: expandRecursively()
            delegate: TreeViewDelegate {
                id: branch
                required property string key
                highlighted: root.folder === key
                contentItem: CheckBox {
                    objectName: branch.key === "home" ? "tb:tree" : "tb:fileCheck." + branch.key
                    text: branch.key === "home" ? "主目录" : root.records.find(r => r.id === branch.key).name
                    tristate: true
                    checkState: root.checks[branch.key]
                    nextCheckState: () => checkState === Qt.Checked ? Qt.Unchecked : Qt.Checked
                    onClicked: root.toggle(branch.key)
                }
                onClicked: {
                    if (key === "home") { root.folder = "home"; root.selected = ""; root.error = "" }
                    else root.open(root.records.find(r => r.id === key))
                }
            }
        }
        SplitView {
            SplitView.fillWidth: true
            orientation: Qt.Vertical
            ScrollView {
                id: scroll
                SplitView.fillHeight: true
                contentWidth: availableWidth
                Component.onCompleted: root.vertical.objectName = Qt.binding(
                    () => root.vertical.size < 1 ? "tb:scrollbar" : "")
                GridLayout {
                    id: fileLayout
                    width: scroll.availableWidth
                    columns: grid.checked ? (width < workspaceData.window.breakpoint ? 2 : 3) : 1
                    Repeater {
                        id: entries
                        model: root.rows
                        RowLayout {
                            id: tile
                            required property int index
                            required property var modelData
                            function selectFile(reason) {
                                root.selected = modelData.id
                                item.forceActiveFocus(reason)
                            }
                            function moveTo(destination) {
                                const next = entries.itemAt(destination)
                                if (next) next.selectFile(Qt.TabFocusReason)
                            }
                            Layout.fillWidth: true
                            Layout.preferredWidth: scroll.availableWidth / parent.columns
                            Layout.minimumWidth: check.implicitWidth
                            CheckBox {
                                id: check
                                visible: !["folder", "locked"].includes(tile.modelData.kind)
                                objectName: "tb:fileCheck." + tile.modelData.id
                                checkState: root.checks[tile.modelData.id]
                                Keys.onPressed: event => {
                                    if (event.key !== (item.mirrored ? Qt.Key_Left : Qt.Key_Right)) return
                                    tile.selectFile(Qt.TabFocusReason)
                                    event.accepted = true
                                }
                                onClicked: root.toggle(tile.modelData.id)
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
                                onClicked: tile.selectFile(Qt.MouseFocusReason)
                                onDoubleClicked: root.open(tile.modelData)
                                Keys.onReturnPressed: root.open(tile.modelData)
                                Keys.onPressed: event => {
                                    const columns = fileLayout.columns
                                    const previous = mirrored ? Qt.Key_Right : Qt.Key_Left
                                    const next = mirrored ? Qt.Key_Left : Qt.Key_Right
                                    if (event.key === Qt.Key_Up)
                                        tile.moveTo(tile.index - columns)
                                    else if (event.key === Qt.Key_Down)
                                        tile.moveTo(tile.index + columns)
                                    else if (event.key === previous && tile.index % columns > 0)
                                        tile.moveTo(tile.index - 1)
                                    else if (event.key === next && tile.index % columns < columns - 1)
                                        tile.moveTo(tile.index + 1)
                                    else if (event.key === Qt.Key_F2)
                                        root.editing = tile.modelData.id
                                    else
                                        return
                                    event.accepted = true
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
                                    function moveLabel() {
                                        const pos = item.mapToItem(ghost.parent, centroid.position)
                                        ghost.x = pos.x
                                        ghost.y = pos.y
                                    }
                                    onActiveChanged: {
                                        if (active) {
                                            moveLabel()
                                            ghost.key = tile.modelData.id
                                            ghost.text = tile.modelData.name
                                            ghost.Drag.active = true
                                        } else {
                                            ghost.Drag.drop()
                                        }
                                    }
                                    onCentroidChanged: if (active) moveLabel()
                                }
                                DropArea {
                                    anchors.fill: parent
                                    enabled: tile.modelData.kind === "folder"
                                    onDropped: event => {
                                        const key = event.source.key
                                        event.acceptProposedAction()
                                        const destination = tile.modelData.id
                                        Qt.callLater(() => {
                                            root.selected = ""
                                            root.update(key, {parent: destination})
                                        })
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
