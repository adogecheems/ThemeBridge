// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: root
    required property var fileNames
    property int zoom: workspaceData.editor.zoom
    readonly property bool dirty: body.text !== workspaceData.editor.text
    readonly property var values: ({mode: ["text", "image", "document"][modes.currentIndex],
                                   previewCaption: caption.text, promptFile: unsaved.visible ? promptName.text : "",
                                   zoom: zoom, dirty: dirty, selectionStart: body.selectionStart,
                                   selectionEnd: body.selectionEnd, composing: body.inputMethodComposing,
                                   preedit: body.preeditText, text: body.text, paperText: paper.text,
                                   findText: find.text, replacementText: replacement.text,
                                   selection: [offset(body.selectionStart), offset(body.selectionEnd)]})
    // Qt 的位置是 UTF-16 偏移，附上按 Unicode 码点计数的半开区间。
    function offset(index) {
        return body.text.slice(0, index).replace(/[\uDC00-\uDFFF]/g, "").length
    }
    function search() {
        if (!find.text) return false
        let index = body.text.indexOf(find.text, body.selectionEnd)
        if (index < 0) index = body.text.indexOf(find.text)
        if (index < 0) return false
        body.select(index, index + find.text.length)
        return true
    }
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
            Label {
                id: caption
                visible: modes.currentIndex === 1
                textFormat: Text.PlainText
                text: root.fileNames.lake + "  " + root.zoom + "%"
            }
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
                    onAccepted: root.search()
                }
                TextField {
                    id: replacement
                    objectName: "tb:replacement"
                    placeholderText: "替换为"
                    Layout.fillWidth: true
                }
                Button {
                    objectName: "tb:replace"
                    text: "替换"
                    enabled: !!find.text && body.text.includes(find.text)
                    onClicked: {
                        if (body.selectedText !== find.text && !root.search()) return
                        const start = body.selectionStart
                        body.remove(start, body.selectionEnd)
                        body.insert(start, replacement.text)
                        body.forceActiveFocus()
                    }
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
                id: paper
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
        contentItem: Label {
            id: promptName
            objectName: "tb:unsaved"
            textFormat: Text.PlainText
            text: root.fileNames.notes
        }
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
