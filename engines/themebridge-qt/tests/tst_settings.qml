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
    header: ToolBar {
        id: bar
        Label { text: "设置" }
    }
    footer: DialogButtonBox {
        id: buttons
        spacing: 23
        Button { id: reset; text: "重置" }
        Button { id: done; text: "完成" }
    }
    RowLayout {
        id: split
        spacing: 17
        anchors.fill: parent
        ScrollView {
            id: pane
            contentWidth: availableWidth
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            ColumnLayout {
                id: body
                spacing: 21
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
                        Label { id: title; text: "视图" }
                        CheckBox { id: choice; text: "显示帮助" }
                        RowLayout {
                            id: option
                            spacing: 25
                            Label { text: "语言" }
                            ComboBox { id: combo; model: ["简体中文", "英语"] }
                        }
                        RowLayout {
                            Label { text: "模式" }
                            RadioButton { id: first; text: "普通" }
                            RadioButton { id: second; text: "快捷" }
                        }
                        RowLayout {
                            Label { text: "数量" }
                            SpinBox { id: amount }
                        }
                        RowLayout {
                            Label { text: "大小" }
                            Slider { Layout.fillWidth: true }
                            Label { id: valueText; text: "65%" }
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

        function test_versioned_geometry() {
            waitForPolish(form)
            if (formSize.version !== 2) {
                compare(split.spacing, 17)
                compare(body.spacing, 21)
                return
            }
            compare(split.spacing, formSize.columnSpacing)
            compare(body.spacing, formSize.columnSpacing)
            compare(bar.height, formSize.barHeight)
            compare(card.verticalPadding, 0)
            compare(title.height, formSize.groupTitleHeight)
            compare(choice.y, formSize.groupTitleHeight)
            compare(choice.width, card.width)
            compare(choice.horizontalPadding, formSize.actionPadding)
            compare(combo.width, formSize.comboWidth)
            compare(amount.width, formSize.spinWidth)
            compare(first.height, formSize.controlHeight)
            compare(second.x - first.x - first.width, formSize.buttonSpacing)
            compare(done.implicitWidth, Math.ceil(done.implicitContentWidth) + 2 * formSize.buttonPadding)
            compare(done.topPadding, formSize.buttonPaddingY)
            combo.Layout.preferredWidth = formSize.comboWidth + 12
            tryCompare(combo, "width", combo.Layout.preferredWidth)
            combo.Layout.preferredWidth = -1
            tryCompare(combo, "width", formSize.comboWidth)
        }
        function test_value_text() {
            waitForPolish(form)
            const current = valueText.width
            const advance = NavigationInput.suffixWidth(valueText.text, valueText.font)
            if (formSize.version === 2 && advance > 0 && advance < valueText.implicitWidth)
                compare(current, advance)
            valueText.text = "1000%"
            tryVerify(() => valueText.width > current)
            valueText.text = "65%"
            tryCompare(valueText, "width", current)
            valueText.font.underline = true
            compare(NavigationInput.suffixWidth(valueText.text, valueText.font), -1)
            tryCompare(valueText.Layout, "preferredWidth", -1)
            valueText.font.underline = false
        }
        function test_unrelated() {
            const icon = other.icon.name
            other.icon.name = ""
            tryCompare(card, "padding", 22)
            compare(form.spacing, 19)
            compare(option.spacing, 25)
            compare(buttons.spacing, 23)
            compare(split.spacing, 17)
            compare(body.spacing, 21)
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
