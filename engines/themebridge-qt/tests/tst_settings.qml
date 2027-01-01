// SPDX-License-Identifier: GPL-3.0-or-later
// 与 tst_navigation.qml 一起运行。设置导航和表单参数可分别关闭。
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtTest
import ThemeBridgeQt.Theme

Page {
    id: page
    width: 480
    height: 306
    footer: DialogButtonBox {
        id: buttons
        spacing: 23
        Button { id: reset; text: "重置" }
        Button { id: done; text: "完成" }
    }
    RowLayout {
        anchors.fill: parent
        ScrollView {
            id: pane
            contentWidth: availableWidth
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            ColumnLayout {
                width: parent.width
                RowLayout {
                    ItemDelegate { text: "主题"; icon.name: "preferences-desktop-theme" }
                    ItemDelegate { id: other; text: "语言"; icon.name: "preferences-desktop-locale" }
                }
                Frame {
                    id: card
                    Layout.fillWidth: true
                    padding: 22
                    contentItem: ColumnLayout {
                        id: form
                        spacing: 19
                        CheckBox { id: choice; text: "显示帮助" }
                        RowLayout {
                            id: option
                            spacing: 25
                            Label { text: "语言" }
                            ComboBox { id: combo; model: ["简体中文", "英语"] }
                        }
                        RowLayout {
                            Label { text: "名称" }
                            TextField { id: field; text: "新建" }
                            Button { text: "生成" }
                        }
                    }
                }
            }
        }
    }

    TestCase {
        name: "SettingsLayout"
        when: windowShown
        readonly property var formSize: NavigationInput.layout
        function test_form() {
            waitForPolish(form)
            if (!formSize.version) {
                compare(form.spacing, 19)
                compare(card.padding, 22)
                compare(option.spacing, 25)
                compare(buttons.spacing, 23)
                return
            }
            compare(choice.height, formSize.actionHeight)
            compare(option.height, choice.height)
            compare(option.y - choice.y, formSize.actionHeight)
            compare(card.padding, formSize.actionPadding)
            compare(option.spacing, formSize.actionSpacing)
            compare(buttons.spacing, formSize.buttonSpacing)
            compare(combo.height, formSize.controlHeight)
            compare(done.height, formSize.controlHeight)
            compare(reset.height, done.height)
            compare(buttons.height, done.height + 2 * formSize.actionPadding)
        }

        function test_unrelated() {
            const icon = other.icon.name
            other.icon.name = ""
            tryCompare(card, "padding", 22)
            compare(form.spacing, 19)
            compare(option.spacing, 25)
            compare(buttons.spacing, 23)
            other.icon.name = icon
        }
        function test_reveal() {
            if (!formSize.version) skip("沿用宿主表单")
            const view = pane.contentItem
            field.forceActiveFocus(Qt.TabFocusReason)
            tryVerify(() => field.mapToItem(view, 0, field.height).y <= view.height)
            page.height -= 44
            tryVerify(() => field.mapToItem(view, 0, field.height).y <= view.height)
            page.height += 44
            verify(field.activeFocus)
            compare(field.text, "新建")
        }
    }
}
