// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Qt.labs.qmlmodels

Item {
    id: root
    required property bool narrow
    property string category: "all"
    property var records: workspaceData.transfers
    property var selection: []
    property string current: ""
    property var undoRows: []
    property bool showDetails: false
    property int sort: 0
    property real nameWidth: 0
    readonly property var record: records.find(r => r.id === current)
    readonly property var rows: {
        const visible = records.filter(r => (category === "all" || category === r.category)
                                      && r.name.toLowerCase().includes(search.text.toLowerCase()))
        if (sort) visible.sort((a, b) => sort * a.name.localeCompare(b.name))
        return visible
    }
    readonly property var list: workspaceClassic ? table : modern
    readonly property var values: ({
        filter: search.text, selected: records.filter(r => selection.includes(r.id)).map(r => r.id),
        scroll: Math.max(0, list.contentY - list.originY), detail: tabs.currentIndex ? "history" : "summary",
        category: record?.category ?? "", transferStatus: record?.status ?? "", filterCategory: category
    })
    // 当前行跟随显示顺序，业务选区仍使用稳定的传输标识。
    function activateRow(index, modifiers, keyboard) {
        if (index < 0 || index >= rows.length) return
        const key = rows[index].id
        let item
        if (workspaceClassic) {
            // 整行只有一个键盘入口。点击任意列都把焦点交给名称列。
            table.selectionModel.setCurrentIndex(table.index(index, 0), ItemSelectionModel.NoUpdate)
            if (keyboard) {
                table.positionViewAtRow(index, TableView.Contain)
                table.forceLayout()
            }
            item = table.itemAtCell(Qt.point(0, index))
        } else {
            modern.currentIndex = index
            if (keyboard) modern.positionViewAtIndex(index, ListView.Contain)
            item = modern.currentItem
        }
        item?.forceActiveFocus(keyboard ? Qt.TabFocusReason : Qt.MouseFocusReason)
        if (keyboard && (modifiers & Qt.ControlModifier)) return

        const keep = modifiers & Qt.ControlModifier
        selection = !keep ? [key] : selection.includes(key)
            ? selection.filter(k => k !== key) : selection.concat([key])
        current = selection.includes(key) ? key : selection[0] ?? ""
        if (!workspaceClassic && narrow && current && !keyboard) {
            showDetails = true
            back.forceActiveFocus(Qt.MouseFocusReason)
        }
    }
    // 滚轮和调整窗口可把活动委托移出视口，保留选区和方向键起点。
    function releaseClipped(view) {
        if (!view.activeFocus) return
        const item = view.Window.window.activeFocusItem
        if (item?.parent === view.contentItem &&
                (item.y + item.height <= view.contentY || item.y >= view.contentY + view.height))
            item.focus = false
    }
    function contextFor(key) {
        if (!selection.includes(key)) selection = [key]
        current = key
        context.popup()
    }
    function update(status) {
        records = records.map(r => selection.includes(r.id) && r.status !== "done"
                              ? Object.assign({}, r, {status: status}) : r)
    }
    function statusLabel(status) {
        return ({running: "传输中", paused: "已暂停", done: "已完成"})[status]
    }
    onNarrowChanged: showDetails = false

    Menu {
        id: context
        popupType: Popup.Item
        onAboutToShow: contentItem.objectName = "tb:context"
        MenuItem {
            objectName: "tb:moveWork"
            text: "移到工作"
            onTriggered: {
                root.undoRows = root.records.filter(r => root.selection.includes(r.id))
                root.records = root.records.map(r => root.selection.includes(r.id)
                               ? Object.assign({}, r, {category: "work"}) : r)
            }
        }
        MenuItem {
            text: "移到个人"
            onTriggered: {
                root.undoRows = root.records.filter(r => root.selection.includes(r.id))
                root.records = root.records.map(r => root.selection.includes(r.id)
                               ? Object.assign({}, r, {category: "personal"}) : r)
            }
        }
    }

    SplitView {
        id: split
        objectName: workspaceClassic ? "transferSplit" : ""
        orientation: workspaceClassic ? Qt.Vertical : Qt.Horizontal
        anchors.fill: parent
        ColumnLayout {
            SplitView.fillWidth: true
            SplitView.fillHeight: true
            SplitView.minimumHeight: commands.implicitHeight + columns.implicitHeight
            visible: workspaceClassic || !root.narrow || !root.showDetails
            ToolBar {
                id: commands
                Layout.fillWidth: true
                RowLayout {
                    anchors.fill: parent
                    TextField {
                        id: search
                        objectName: "tb:search"
                        placeholderText: "搜索传输"
                        Layout.fillWidth: true
                        selectByMouse: true
                    }
                    ToolButton {
                        visible: root.undoRows.length > 0
                        objectName: "tb:undo"
                        text: "撤销"
                        icon.name: "edit-undo-symbolic"
                        onClicked: {
                            root.records = root.records.map(r => {
                                const previous = root.undoRows.find(old => old.id === r.id)
                                return previous ? Object.assign({}, r, {category: previous.category}) : r
                            })
                            root.undoRows = []
                        }
                    }
                    ToolButton {
                        text: root.record?.status === "paused" ? "继续" : "暂停"
                        enabled: !!root.record && root.record.status !== "done"
                        objectName: root.record?.status === "paused" ? "tb:resume" : "tb:pause"
                        icon.name: root.record?.status === "paused" ? "media-playback-start-symbolic"
                                                                   : "media-playback-pause-symbolic"
                        onClicked: root.update(root.record.status === "paused" ? "running" : "paused")
                    }
                    Label { text: root.rows.length + " 项" }
                }
            }
            RowLayout {
                id: columns
                Layout.fillWidth: true
                readonly property real first: root.nameWidth > 0 ? Math.min(parent.width * 0.65, root.nameWidth) : parent.width * 0.47
                ToolButton {
                    objectName: "tb:sortName"
                    text: "名称"
                    icon.name: root.sort < 0 ? "view-sort-descending-symbolic" : "view-sort-ascending-symbolic"
                    Layout.preferredWidth: columns.first - grip.implicitWidth
                    onClicked: root.sort = root.sort === 1 ? -1 : 1
                }
                ToolSeparator {
                    id: grip
                    MouseArea {
                        objectName: "tb:columnGrip"
                        anchors.fill: parent
                        cursorShape: Qt.SplitHCursor
                        hoverEnabled: true
                        // 把起点和当前位置都换到静止的表头坐标，避免手柄重排时重复累计位移。
                        property real anchor
                        onPressed: event => anchor = columns.first - mapToItem(columns, event.x, event.y).x
                        onPositionChanged: event => {
                            if (pressed)
                                root.nameWidth = Math.max(columns.width * 0.25,
                                                          anchor + mapToItem(columns, event.x, event.y).x)
                        }
                    }
                }
                Label { text: "进度"; Layout.fillWidth: true }
                Label { text: "大小"; visible: workspaceClassic; Layout.preferredWidth: columns.parent.width / 6 }
                Label { text: "状态"; Layout.preferredWidth: columns.parent.width / 6 }
                onFirstChanged: if (table) table.forceLayout()
            }
            StackLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: workspaceClassic ? 1 : 0
                ListView {
                    id: modern
                    objectName: "tb:list"
                    clip: true
                    model: workspaceClassic ? [] : root.rows
                    Keys.onUpPressed: event => root.activateRow(currentIndex - 1, event.modifiers, true)
                    Keys.onDownPressed: event => root.activateRow(currentIndex + 1, event.modifiers, true)
                    onContentYChanged: root.releaseClipped(modern)
                    onHeightChanged: root.releaseClipped(modern)
                    ScrollBar.vertical: ScrollBar {}
                    delegate: ItemDelegate {
                        id: row
                        required property int index
                        required property var modelData
                        width: modern.width
                        objectName: "tb:row." + modelData.id
                        Accessible.name: modelData.name
                        highlighted: root.selection.includes(modelData.id)
                        readonly property bool rowSelected: highlighted
                        onClicked: root.activateRow(index, rowPoint.keys, false)
                        PointHandler {
                            id: rowPoint
                            property int keys
                            onActiveChanged: if (active) keys = point.modifiers
                        }
                        TapHandler {
                            acceptedButtons: Qt.RightButton
                            onTapped: root.contextFor(row.modelData.id)
                        }
                        contentItem: RowLayout {
                            Label {
                                text: row.modelData.name
                                elide: Text.ElideRight
                                Layout.preferredWidth: columns.first - row.leftPadding
                            }
                            ProgressBar {
                                objectName: "tb:progress." + row.modelData.id
                                value: row.modelData.progress
                                to: 100
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                            }
                            Label { text: row.modelData.progress + "%" }
                            Label { text: root.statusLabel(row.modelData.status) }
                        }
                    }
                }
                TableView {
                    id: table
                    objectName: "tb:list"
                    clip: true
                    pointerNavigationEnabled: false
                    // 键盘连续移动时，同步定位到下一行再交出焦点，避免代理仍在屏外。
                    animate: false
                    selectionModel: ItemSelectionModel { model: table.model }
                    Keys.onUpPressed: event => root.activateRow(currentRow - 1, event.modifiers, true)
                    Keys.onDownPressed: event => root.activateRow(currentRow + 1, event.modifiers, true)
                    onContentYChanged: root.releaseClipped(table)
                    onHeightChanged: root.releaseClipped(table)
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar {}
                    columnWidthProvider: column => [columns.first, width - columns.first - width / 3,
                                                    width / 6, width / 6][column]
                    model: TableModel {
                        TableModelColumn { display: "name" }
                        TableModelColumn { display: "progress" }
                        TableModelColumn { display: "sizeMiB" }
                        TableModelColumn { display: "status" }
                        rows: workspaceClassic ? root.rows.map(r => ({name: r.name, progress: r.progress + "%", sizeMiB: r.sizeMiB + " MiB", status: root.statusLabel(r.status)})) : []
                    }
                    delegate: TableViewDelegate {
                        id: cell
                        readonly property var record: root.rows[row]
                        readonly property bool rowSelected: !!record && root.selection.includes(record.id)
                        objectName: column === 0 && record ? "tb:row." + record.id : ""
                        highlighted: rowSelected
                        text: !record ? "" : column === 0 ? record.name : column === 1 ?
                            record.progress + "%" : column === 2 ? record.sizeMiB + " MiB" : root.statusLabel(record.status)
                        onClicked: root.activateRow(row, cellPoint.keys, false)
                        TableView.onPooled: focus = false
                        PointHandler {
                            id: cellPoint
                            property int keys
                            onActiveChanged: if (active) keys = point.modifiers
                        }
                        TapHandler {
                            acceptedButtons: Qt.RightButton
                            onTapped: root.contextFor(cell.record.id)
                        }
                        ProgressBar {
                            visible: cell.column === 1
                            objectName: visible && cell.record ? "tb:progress." + cell.record.id : ""
                            value: cell.record?.progress ?? 0
                            to: 100
                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            width: parent.width / 2
                        }
                    }
                }
            }
            Label {
                objectName: "tb:emptyResult"
                visible: !root.rows.length
                text: workspaceData.controls.empty
                Layout.alignment: Qt.AlignCenter
            }
        }
        Page {
            objectName: "tb:details"
            implicitWidth: tabs.implicitWidth
            visible: workspaceClassic || !root.narrow || root.showDetails
            SplitView.preferredWidth: root.narrow ? split.width : split.width / 3
            SplitView.preferredHeight: split.height / 3
            SplitView.minimumHeight: tabs.implicitHeight
            header: RowLayout {
                ToolButton {
                    id: back
                    objectName: "tb:back"
                    visible: !workspaceClassic && root.narrow
                    text: "返回"
                    icon.name: "go-previous-symbolic"
                    onClicked: root.showDetails = false
                }
                TabBar {
                    id: tabs
                    Layout.fillWidth: true
                    TabButton { objectName: "tb:summary"; text: "概览" }
                    TabButton { objectName: "tb:history"; text: "记录" }
                }
            }
            ScrollView {
                anchors.fill: parent
                contentWidth: availableWidth
                Label {
                    wrapMode: Text.Wrap
                    text: !root.record ? "选择传输以查看详情" : tabs.currentIndex
                        ? workspaceData.clock.slice(11, 16) + "  " + root.statusLabel(root.record.status)
                        : [root.record.name, root.record.sizeMiB + " MiB", root.record.progress + "%",
                           root.statusLabel(root.record.status)].join("\n")
                }
            }
        }
    }
}
