// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: root
    property int zoom: workspaceData.editor.zoom
    readonly property bool dirty: body.text !== workspaceData.editor.text
    readonly property var values: ({mode: ["text", "image", "document"][modes.currentIndex],
                                   zoom: zoom, dirty: dirty, selectionStart: body.selectionStart,
                                   selectionEnd: body.selectionEnd, composing: body.inputMethodComposing})
    signal leave()
    function closeDocument() {
        if (dirty) unsaved.open()
        else leave()
    }
    ToolBar {
        Layout.fillWidth: true
        RowLayout {
            anchors.fill: parent
            TabBar {
                id: modes
                Layout.fillWidth: true
                TabButton { objectName: "tb:text"; text: "文本" }
                TabButton { objectName: "tb:image"; text: "图片" }
                TabButton { objectName: "tb:document"; text: "文档" }
            }
            ToolButton {
                objectName: "tb:zoomOut"
                visible: modes.currentIndex === 1
                text: "缩小"
                icon.name: "zoom-out-symbolic"
                display: AbstractButton.IconOnly
                enabled: root.zoom > 25
                onClicked: root.zoom -= 25
            }
            Label { visible: modes.currentIndex === 1; text: root.zoom + "%" }
            ToolButton {
                objectName: "tb:zoomIn"
                visible: modes.currentIndex === 1
                text: "放大"
                icon.name: "zoom-in-symbolic"
                display: AbstractButton.IconOnly
                enabled: root.zoom < 400
                onClicked: root.zoom += 25
            }
            ToolButton {
                id: close
                objectName: "tb:close"
                icon.name: "window-close-symbolic"
                text: root.dirty ? "关闭未保存文档" : "关闭"
                display: AbstractButton.IconOnly
                onClicked: root.closeDocument()
            }
        }
    }
    StackLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        currentIndex: modes.currentIndex
        ColumnLayout {
            RowLayout {
                TextField {
                    id: find
                    objectName: "tb:find"
                    placeholderText: "查找"
                    Layout.fillWidth: true
                    onAccepted: {
                        if (!text) return
                        let index = body.text.indexOf(text, body.selectionEnd)
                        if (index < 0) index = body.text.indexOf(text)
                        if (index >= 0) body.select(index, index + text.length)
                    }
                }
                TextField {
                    id: replacement
                    objectName: "tb:replacement"
                    placeholderText: "替换为"
                    Layout.fillWidth: true
                }
                Button {
                    objectName: "tb:replace"
                    text: "全部替换"
                    enabled: !!find.text && body.text.includes(find.text)
                    onClicked: body.text = body.text.split(find.text).join(replacement.text)
                }
            }
            ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                TextArea {
                    id: body
                    objectName: "tb:body"
                    text: workspaceData.editor.text
                    wrapMode: TextEdit.Wrap
                    selectByMouse: true
                    persistentSelection: true
                }
            }
        }
        ScrollView {
            id: preview
            clip: true
            Image {
                objectName: "tb:preview"
                source: workspaceFiles + "preview.png"
                width: Math.min(preview.availableWidth, preview.availableHeight) * root.zoom / 200
                height: width * sourceSize.height / sourceSize.width
                smooth: false
            }
        }
        ScrollView {
            id: document
            // 文档文字和纸色属于内容，工具区保持真实控件配色。
            TextEdit {
                objectName: "tb:paper"
                text: workspaceData.editor.paper
                readOnly: true
                selectByMouse: true
                color: "black"
                width: Math.max(implicitWidth, document.availableWidth * 0.75)
                height: Math.max(implicitHeight, width * Math.SQRT2)
                horizontalAlignment: Text.AlignHCenter
                Rectangle { anchors.fill: parent; color: "white"; z: -1 }
            }
        }
    }
    Dialog {
        id: unsaved
        width: root.width / 2
        title: workspaceData.errors.dirty
        modal: true
        anchors.centerIn: parent
        popupType: Popup.Item
        contentItem: Label { objectName: "tb:unsaved"; text: "Notes.txt" }
        footer: DialogButtonBox {
            Button {
                objectName: "tb:keep"
                text: "继续编辑"
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
            Button {
                objectName: "tb:discard"
                text: "放弃修改"
                DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            }
        }
        onAccepted: {
            body.text = workspaceData.editor.text
            root.leave()
        }
        onRejected: body.forceActiveFocus()
    }
}
