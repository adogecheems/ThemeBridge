// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ThemeBridgeQt as Style
import ThemeBridgeQt.Theme

Page {
    id: root
    objectName: "workspace"
    LayoutMirroring.enabled: Qt.application.layoutDirection === Qt.RightToLeft
    LayoutMirroring.childrenInherit: true
    property string page: workspaceInitialPage
    readonly property bool settings: page === "preferences"
    readonly property bool narrow: width < workspaceData.window.breakpoint
    property bool collapsed: false
    property var saved: workspaceData.preferences
    readonly property var currentSettings: workspaceClassic ? classicForm.item : modernForm.item
    readonly property var quickLoad: ({
        direction: root.mirrored ? "rtl" : "ltr",
        quickLoaded: options instanceof Style.ToolButton && options.background.control === options,
        styleId: ThemeBridge.styleId, requestedTheme: ThemeBridge.requestedTheme,
        fallbackReason: ThemeBridge.fallbackReason, drawingFallbackReason: ThemeBridge.drawingFallbackReason,
        drawingStyle: ThemeBridge.drawingStyle, highContrast: ThemeBridge.highContrast
    })
    readonly property string dialog: settings ? currentSettings?.dialog ?? ""
                                         : page === "files" ? files.dialog
                                         : page === "controls" ? gallery.dialog : ""
    readonly property string valuesJson: JSON.stringify(Object.assign(
        {notify: saved.notify, draftNotify: saved.notify, narrow: narrow}, transfer.values,
        settings ? currentSettings?.values ?? {} :
        page === "files" ? files.values : page === "devices" ? devices.values :
        page === "editor" ? editor.values : page === "controls" ? gallery.values : {}))

    function navigate(key) {
        drawer.close()
        root.page = key
        if (workspaceClassic && key === "devices") root.collapsed = false
        if (settings && workspaceClassic)
            prefs.requestActivate()
    }
    function finishSettings(value) {
        if (value)
            saved = value
        page = "transfers"
        Window.window.requestActivate()
        options.forceActiveFocus()
    }
    onNarrowChanged: {
        if (!narrow) drawer.close()
        if (workspaceClassic) collapsed = narrow && page !== "devices"
    }

    header: ColumnLayout {
        visible: !root.settings || workspaceClassic
        spacing: 0
        MenuBar {
            objectName: "tb:menubar"
            visible: workspaceClassic
            Layout.fillWidth: true
            Menu {
                title: "文件(&F)"
                popupType: Popup.Item
                onAboutToShow: contentItem.objectName = "tb:menu"
                MenuItem { text: "文件浏览器"; onTriggered: root.navigate("files") }
                MenuItem { text: "首选项"; onTriggered: root.navigate("preferences") }
                MenuSeparator {}
                MenuItem { text: "退出"; onTriggered: root.Window.window.close() }
            }
            Menu {
                title: "视图(&V)"
                popupType: Popup.Item
                onAboutToShow: contentItem.objectName = "tb:menu"
                Repeater {
                    model: workspaceData.pages
                    MenuItem {
                        required property var modelData
                        text: modelData.name
                        onTriggered: root.navigate(modelData.id)
                    }
                }
            }
        }
        ToolBar {
            objectName: workspaceClassic ? "tb:toolbar" : "tb:header"
            Layout.fillWidth: true
            RowLayout {
                anchors.fill: parent
                ToolButton {
                    id: drawerButton
                    objectName: "tb:drawerButton"
                    visible: !workspaceClassic && root.narrow
                    icon.name: "open-menu-symbolic"
                    text: "导航"
                    onClicked: drawer.open()
                }
                ToolButton {
                    objectName: "tb:collapse"
                    visible: workspaceClassic
                    icon.name: "sidebar-show-symbolic"
                    text: "侧栏"
                    checkable: true
                    checked: !root.collapsed
                    onClicked: root.collapsed = !root.collapsed
                }
                Label {
                    visible: !root.narrow
                    text: workspaceData.pages.find(p => p.id === root.page).name
                    font.bold: true
                }
                ToolSeparator { visible: !root.narrow }
                Item { Layout.fillWidth: true }
                ToolButton {
                    id: options
                    objectName: root.page === "transfers" ? "tb:preferences" : ""
                    icon.name: "preferences-system-symbolic"
                    text: "首选项"
                    onClicked: root.navigate("preferences")
                }
                ToolButton {
                    objectName: "tb:overflow"
                    visible: workspaceClassic
                    icon.name: "open-menu-symbolic"
                    text: "更多"
                    onClicked: overflow.open()
                    Menu {
                        id: overflow
                        popupType: Popup.Item
                        onAboutToShow: contentItem.objectName = "tb:menu"
                        Repeater {
                            model: workspaceData.pages
                            MenuItem {
                                required property var modelData
                                text: modelData.name
                                onTriggered: root.navigate(modelData.id)
                            }
                        }
                    }
                }
            }
        }
    }
    footer: ToolBar {
        visible: workspaceClassic
        objectName: "tb:statusbar"
        RowLayout {
            anchors.fill: parent
            Label { text: "已选择 " + transfer.values.selected.length + " 项" }
            Item { Layout.fillWidth: true }
            Label { text: workspaceData.clock.slice(0, 16).replace("T", " ") }
        }
    }

    component Side: ColumnLayout {
        Repeater {
            model: workspaceData.pages.filter(p => p.id !== "preferences")
            ItemDelegate {
                required property var modelData
                objectName: "pageLink:" + modelData.id
                Layout.fillWidth: true
                icon.name: modelData.icon
                text: modelData.name
                highlighted: modelData.id === root.page
                onClicked: root.navigate(modelData.id)
            }
        }
        ToolSeparator { orientation: Qt.Horizontal; Layout.fillWidth: true }
        Label {
            visible: root.page === "transfers" || root.page === "devices"
            text: root.page === "devices" ? "设备" : "传输分类"
            font.bold: true
        }
        Repeater {
            id: choices
            model: root.page === "devices" ? workspaceData.devices
                 : root.page === "transfers" && !workspaceClassic ? workspaceData.categories : []
            ItemDelegate {
                required property int index
                required property var modelData
                Layout.fillWidth: true
                objectName: "tb:" + (root.page === "devices" ? "device." : "category.") + modelData.id
                icon.name: root.page === "devices" ? "computer-symbolic" : "folder-symbolic"
                text: modelData.name
                highlighted: modelData.id === (root.page === "devices" ? devices.selected : transfer.category)
                readonly property bool rowSelected: highlighted
                function chooseDevice(reason) {
                    forceActiveFocus(reason)
                    devices.choose(modelData.id)
                }
                Keys.onPressed: event => {
                    if (root.page !== "devices" || ![Qt.Key_Up, Qt.Key_Down].includes(event.key))
                        return
                    const next = choices.itemAt(index + (event.key === Qt.Key_Up ? -1 : 1))
                    if (next) next.chooseDevice(Qt.TabFocusReason)
                    event.accepted = true
                }
                onClicked: {
                    if (root.page === "devices") chooseDevice(Qt.MouseFocusReason)
                    else transfer.category = modelData.id
                    drawer.close()
                }
            }
        }
        TreeView {
            id: categories
            visible: root.page === "transfers" && workspaceClassic
            model: categoryModel
            selectionModel: ItemSelectionModel { model: categoryModel }
            columnWidthProvider: () => width
            onCurrentRowChanged: {
                if (visible && currentRow >= 0)
                    transfer.category = workspaceData.categories[currentRow].id
            }
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            Component.onCompleted: expandRecursively()
            delegate: TreeViewDelegate {
                required property string key
                objectName: "tb:category." + key
                highlighted: transfer.category === key
                readonly property bool rowSelected: highlighted
                onClicked: transfer.category = key
                Keys.onSpacePressed: transfer.category = key
                Keys.onReturnPressed: transfer.category = key
            }
        }
        Item { visible: !categories.visible; Layout.fillHeight: true }
    }

    Drawer {
        id: drawer
        interactive: root.narrow && !workspaceClassic && !root.settings
        height: root.Window.height
        width: Math.min(root.width, navigation.implicitWidth + leftPadding + rightPadding)
        contentItem: Side { id: navigation; objectName: "tb:drawer" }
        onClosed: if (drawerButton.visible) drawerButton.forceActiveFocus()
    }

    SplitView {
        anchors.fill: parent
        visible: !root.settings || workspaceClassic
        Pane {
            objectName: "tb:sidebar"
            visible: workspaceClassic ? !root.collapsed : !root.narrow
            SplitView.minimumWidth: implicitWidth
            contentItem: Side {}
        }
        StackLayout {
            SplitView.fillWidth: true
            currentIndex: Math.max(0, ["transfers", "files", "devices", "editor", "controls"].indexOf(root.page))
            Transfers { id: transfer; narrow: root.narrow }
            Files { id: files }
            Devices { id: devices }
            Editor { id: editor; fileNames: files.values.fileNames; onLeave: root.navigate("transfers") }
            Gallery { id: gallery }
        }
    }
    component PreferencesLoader: Loader {
        anchors.fill: parent
        sourceComponent: SettingsForm {
            saved: root.saved
            onFinished: value => root.finishSettings(value)
        }
    }
    PreferencesLoader {
        id: modernForm
        active: root.settings && !workspaceClassic
    }
    ApplicationWindow {
        id: prefs
        objectName: "settingsWindow"
        title: "首选项"
        modality: Qt.WindowModal
        flags: Qt.Dialog
        width: workspaceData.window.small[0]
        height: workspaceData.window.small[1]
        visible: root.settings && workspaceClassic
        onClosing: root.finishSettings(null)
        PreferencesLoader {
            id: classicForm
            objectName: "tb:settingsDialog"
            active: root.settings && workspaceClassic
        }
    }
}
