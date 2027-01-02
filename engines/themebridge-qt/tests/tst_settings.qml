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
        Label { id: heading; text: "设置"; font.bold: false }
    }
    footer: DialogButtonBox {
        id: buttons
        alignment: Qt.AlignRight
        spacing: 23
        Button { id: reset; text: "重置" }
        Button { id: done; text: "完成"; DialogButtonBox.buttonRole: DialogButtonBox.ApplyRole }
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
                            Slider { id: progress; Layout.fillWidth: true }
                            Label { id: valueText; text: "65%" }
                        }
                        RowLayout {
                            Label { text: "名称" }
                            TextField { id: field; text: "新建" }
                            Button { id: generate; text: "生成" }
                        }
                    }
                }
            }
        }
    }

    TestCase {
        name: "SettingsLayout"
        when: windowShown
        Component {
            id: tallButton
            Button { text: "保存"; implicitHeight: 72 }
        }
        // 用按钮在盒子中的实际坐标核对外距，覆盖内容列表自身的偏移。
        function checkFooterPadding() {
            for (const button of [reset, done]) {
                verify(button.visible)
                const top = button.mapToItem(buttons, 0, 0).y
                compare(top, formSize.actionPadding)
                compare(buttons.height - top - button.height, formSize.actionPadding)
            }
        }
        function test_footer_request() {
            const host = createTemporaryObject(tallButton, page)
            verify(host)
            const originalWidth = page.width
            page.width = 360
            buttons.addItem(host)
            try {
                // 按钮盒可能先分配 72，再接入表单，等新增按钮本身也已托管。
                if (formSize.paint) tryCompare(host, "_formPaint", formSize.paint)
                tryCompare(done, "height", 72)
                compare(host.height, 72)
                if (formSize.version === 2) {
                    host.visible = false
                    tryCompare(done, "height", formSize.controlHeight)
                    checkFooterPadding()
                    host.visible = true
                    tryCompare(done, "height", 72)
                    checkFooterPadding()
                }
                // 分配完成后，宿主还可以单独指定按钮高度。
                host.height = 83
                for (const pixels of [15, 21, 27, 15]) {
                    page.font = Qt.font({pixelSize: pixels})
                    waitForPolish(buttons)
                    compare(host.implicitHeight, 72)
                    compare(host.height, 83)
                    compare(done.height, 72)
                    if (formSize.version === 2) checkFooterPadding()
                }
            } finally {
                buttons.removeItem(host)
                page.width = originalWidth
                page.font = undefined
            }
            if (formSize.version === 2) {
                tryCompare(host, "_formPaint", null)
                tryCompare(done, "topPadding", formSize.buttonPaddingY)
                tryCompare(done, "height", formSize.controlHeight)
            }
        }
        readonly property var formSize: NavigationInput.formLayout(NavigationInput.layout, page.font)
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
            if (formSize.version === 2) checkFooterPadding()
        }

        function test_body_height() {
            if (formSize.version !== 2) skip("只调整第二版表单")
            const base = NavigationInput.layout
            const before = base.controlHeight
            // 27 像素的单行框为 40.5，向上取整。页脚与表单共用增长量。
            const large = NavigationInput.formLayout(base, Qt.font({pixelSize: 27}))
            const fieldHeight = Math.max(before, 41 + 2 * base.buttonPaddingY)
            compare(large.controlHeight, fieldHeight)
            compare(large.actionHeight, base.actionHeight + fieldHeight - before)
            compare(NavigationInput.layout.controlHeight, before)
            try {
                page.font = Qt.font({pixelSize: 27})
                tryCompare(choice, "height", large.actionHeight)
                tryCompare(combo, "height", fieldHeight)
                tryCompare(done, "height", fieldHeight)
            } finally {
                page.font = undefined
            }
            tryCompare(done, "height", formSize.controlHeight)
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
            const gap = first.mirrored ? first.x - second.x - second.width
                                       : second.x - first.x - first.width
            compare(gap, formSize.buttonSpacing)
            compare(done.implicitWidth, Math.ceil(done.implicitContentWidth) + 2 * formSize.buttonPadding)
            compare(done.topPadding, formSize.buttonPaddingY)
            combo.Layout.preferredWidth = formSize.comboWidth + 12
            tryCompare(combo, "width", combo.Layout.preferredWidth)
            combo.Layout.preferredWidth = -1
            tryCompare(combo, "width", formSize.comboWidth)
        }
        function test_header() {
            waitForPolish(form)
            if (!formSize.paint) {
                compare(heading.x, 0)
                verify(!heading.font.bold)
                return
            }
            function centered() {
                const center = heading.mapToItem(bar, heading.width / 2, heading.height / 2)
                return Math.abs(center.x - bar.width / 2) <= 0.5
                    && Math.abs(center.y - bar.height / 2) <= 0.5
            }
            tryVerify(centered)
            verify(heading.font.bold)
            compare(heading.color, formSize.paint.text)
            const label = heading.text
            heading.text = "传输与设备管理"
            tryVerify(centered)
            heading.text = label
            const extra = createTemporaryObject(secondTitle, bar.contentItem)
            verify(extra)
            tryCompare(heading, "x", 0)
            verify(!heading.font.bold)
            extra.destroy()
            tryVerify(centered)
        }
        Component { id: secondTitle; Label { text: "其他" } }
        Component {
            id: customButton
            Button {
                text: "宿主按钮"
                contentItem: Text { text: "应用内容" }
            }
        }
        NavigationText {
            id: strongProbe
            visible: false
            text: "HTTPS"
            font: combo.font
            color: "black"
        }
        function test_form_glyphs() {
            if (!formSize.paint) {
                compare(combo.contentItem.opacity, 1)
                compare(done.contentItem.opacity, 1)
                compare(title.opacity, 1)
                return
            }
            // 插件可在缺少 Pango 时构建。独立字形探针与宽度查询共同核实回退。
            if (!strongProbe.themeBridgePaintedText) {
                compare(NavigationInput.suffixWidth("65%", field.font), -1)
                compare(combo.contentItem.opacity, 1)
                compare(done.contentItem.opacity, 1)
                compare(title.opacity, 1)
                return
            }
            const custom = createTemporaryObject(customButton, page, {_formPaint: formSize.paint})
            verify(custom)
            compare(custom.contentItem.opacity, 1)
            compare(custom.contentItem.text, "应用内容")
            const previousWidth = combo.Layout.maximumWidth
            const label = combo.displayText
            const action = done.text
            const name = title.text
            try {
                combo.displayText = "HTTPS"
                tryCompare(combo.contentItem, "opacity", 0)
                tryCompare(done.contentItem, "opacity", 0)
                tryCompare(title, "opacity", 0)
                combo.editable = true
                compare(combo.contentItem.opacity, 1)
                combo.editable = false
                tryCompare(combo.contentItem, "opacity", 0)
                combo.Layout.maximumWidth = 100
                combo.displayText = "HTTPS".repeat(80)
                tryCompare(combo, "width", 100)
                tryCompare(combo.contentItem, "opacity", 1)
                done.text = "\u2066Sync\u2069 保存"
                tryCompare(done.contentItem, "opacity", 1)
                done.text = "&保存"
                tryCompare(done.contentItem, "opacity", 1)
                done.text = "保存"
                done.icon.name = "document-save"
                compare(done.contentItem.opacity, 1)
                done.icon.name = ""
                tryCompare(done.contentItem, "opacity", 0)
                title.text = "<b>视图</b>"
                tryCompare(title, "opacity", 1)
                title.text = "名称\n与图标"
                compare(title.opacity, 1)
            } finally {
                combo.Layout.maximumWidth = previousWidth
                combo.displayText = label
                combo.editable = false
                done.icon.name = ""
                done.text = action
                title.text = name
            }
        }
        function test_form_text() {
            waitForPolish(form)
            if (!formSize.paint)
                return
            for (const control of [heading, title, reset, done, generate, combo])
                compare(control.font.weight, ThemeBridge.formStrongWeight)
            const arrow = combo.indicator
            const center = arrow.x + arrow.width / 2
            compare(combo.mirrored ? center : combo.width - center,
                    Math.min(formSize.buttonPadding, combo.height / 2, combo.width / 4))
            const original = combo.editable
            try {
                combo.editable = true
                compare(combo.font.weight, field.font.weight)
            } finally {
                combo.editable = original
            }
            compare(combo.font.weight, ThemeBridge.formStrongWeight)
        }

        function test_form_selection() {
            waitForPolish(form)
            const paint = formSize.paint ?? null
            for (const control of [choice, first, progress])
                compare(control._formPaint, paint)
            if (paint) {
                compare(choice.indicator.radius, ThemeBridge.formCheckRadius)
                compare(first.indicator.border.width, ThemeBridge.formChoiceStroke)
                const dot = first.indicator.children.find(item => item.color === first.indicator.symbol
                                                         && item.width === item.height && item.width < first.indicator.width)
                verify(!!dot)
                compare(dot.width, ThemeBridge.formRadioDot)
            }
            if (paint?.stroke !== 2) return
            compare(choice.indicator.border.color, paint.border)
            compare(first.indicator.border.color, paint.border)
            choice.checked = first.checked = true
            for (const control of [choice, first]) {
                compare(control.indicator.color, paint.accent)
                compare(control.indicator.symbol, paint.onAccent)
            }
            compare(progress.background.children[0].color, paint.accent)
            choice.checked = first.checked = false
        }

        Component { id: standalone; Slider {} }
        function test_form_mark() {
            waitForPolish(form)
            if (!formSize.paint) return
            const mark = choice.indicator
            const strokes = mark.children.filter(item => "first" in item)
            compare(strokes.length, 2)
            const saved = choice.checkState
            try {
                choice.checkState = Qt.Checked
                for (const line of strokes) {
                    compare(line.start, ThemeBridge.formTick[line.first ? 0 : 1])
                    compare(line.end, ThemeBridge.formTick[line.first ? 1 : 2])
                    compare(line.height, ThemeBridge.formMarkStroke)
                    compare(line.x + line.width / 2, (line.start.x + line.end.x) / 2)
                    compare(line.y + line.height / 2, (line.start.y + line.end.y) / 2)
                }
                choice.checkState = Qt.PartiallyChecked
                const dash = strokes.find(line => !line.first)
                compare(dash.start, ThemeBridge.formDash[0])
                compare(dash.end, ThemeBridge.formDash[1])
                compare(dash.rotation, 0)
            } finally {
                choice.checkState = saved
            }
        }

        function test_stepper_edges() {
            waitForPolish(form)
            if (!formSize.paint || !formSize.spinStepWidth)
                return
            const width = formSize.spinStepWidth
            const original = amount.value
            const mirrored = amount.LayoutMirroring.enabled
            amount.forceActiveFocus(Qt.TabFocusReason)
            tryVerify(() => amount.mapToItem(pane, 0, amount.height).y <= pane.height)
            try {
                for (const rtl of [false, true]) {
                    amount.LayoutMirroring.enabled = rtl
                    tryCompare(amount, "mirrored", rtl)
                    compare(amount.up.indicator.width, width)
                    compare(amount.down.indicator.width, width)
                    compare(amount.up.indicator.x, rtl ? 0 : amount.width - width)
                    compare(amount.down.indicator.x, rtl ? width : amount.width - width * 2)
                    // 真实点击分隔线两侧，位置随布局方向翻转。
                    amount.value = 4
                    const boundary = rtl ? width : amount.width - width
                    mouseClick(amount, rtl ? boundary - 1 : boundary, amount.height / 2)
                    compare(amount.value, 5)
                    mouseClick(amount, rtl ? boundary : boundary - 1, amount.height / 2)
                    compare(amount.value, 4)
                    mouseClick(amount, rtl ? width * 2 : amount.width - width * 2 - 1, amount.height / 2)
                    compare(amount.value, 4)
                }
            } finally {
                amount.LayoutMirroring.enabled = mirrored
                amount.value = original
            }
        }
        function test_managed_handle() {
            waitForPolish(form)
            const paint = formSize.paint
            if (paint?.stroke !== 2) return
            compare(progress.handle.width, formSize.indicatorSize)
            compare(progress.handle.height, formSize.indicatorSize)
            compare(progress.handle.color, paint.onAccent)
            compare(progress.handle.rimColor, paint.border)
            const fallback = createTemporaryObject(standalone, page, { visible: false, enabled: false })
            progress.enabled = false
            try {
                compare(progress.handle.color, fallback.handle.color)
                compare(progress.handle.rimColor, fallback.handle.rimColor)
                const disabled = Qt.alpha(paint.accent, progress.background.strength)
                compare(progress.background.children[0].color, Qt.tint(progress.palette.window, disabled))
            } finally {
                progress.enabled = true
            }
        }
        function test_scale_track() {
            waitForPolish(form)
            const paint = formSize.paint
            if (!paint) {
                compare(progress.background.form, null)
                return
            }
            compare(progress.background.color, paint.border)
            compare(progress.background.height, 4)
            compare(progress.background.children[0].height, 4)
            // 单独执行时滑块还在滚动窗口外，先通过键盘焦点确认可操作。
            progress.forceActiveFocus(Qt.TabFocusReason)
            tryVerify(() => progress.mapToItem(pane, 0, 0).y >= 0
                            && progress.mapToItem(pane, 0, progress.height).y <= pane.height)
            const old = progress.value
            const center = progress.width / 2
            const y = progress.height / 2
            for (const delta of [15, -15]) {
                progress.value = 0.5
                const target = center + (progress.mirrored ? -delta : delta)
                mousePress(progress, center, y)
                mouseMove(progress, target, y)
                verify(progress.pressed)
                compare(progress.background.color, paint.border)
                mouseRelease(progress, target, y)
                verify(delta > 0 ? progress.value > 0.5 : progress.value < 0.5)
            }
            progress.value = old
            const fallback = createTemporaryObject(standalone, page, { visible: false, enabled: false })
            compare(fallback.background.form, null)
            progress.enabled = false
            compare(progress.background.color, fallback.background.color)
            progress.enabled = true
        }

        function test_surfaces() {
            waitForPolish(form)
            const paint = formSize.paint
            if (!paint) {
                compare(done._formPaint, null)
                compare(combo._formPaint, null)
                compare(field._formPaint, null)
                compare(amount._formPaint, null)
                return
            }
            compare(page.background.color, paint.window)
            compare(bar.background.color, paint.window)
            compare(buttons.background.color, paint.card)
            compare(card.background.color, paint.card)
            compare(card.background.radius, paint.cardRadius)
            compare(card.background.border.width, paint.stroke)
            compare(card.background.border.color, paint.border)
            compare(card.background.y, title.height)
            compare(card.background.height + title.height, card.height)
            compare(title.mapToItem(card, 0, 0).x, page.mirrored ? card.width - title.width : 0)
            tryCompare(done.background, "color", paint.accent)
            compare(done.palette.buttonText, paint.onAccent)
            reset.highlighted = true
            tryCompare(reset.background, "color", paint.accent)
            compare(reset.palette.brightText, paint.onAccent)
            reset.highlighted = false
            tryCompare(reset.background, "color", paint.button)
            compare(reset.palette.buttonText, paint.text)
            compare(combo.background.color, paint.button)
            compare(amount.background.color, paint.button)
            compare(field.background.color, paint.button)
            if (amount.mirrored) {
                compare(amount.up.indicator.x, 0)
                compare(amount.down.indicator.x, amount.up.indicator.width)
            } else {
                compare(amount.up.indicator.x + amount.up.indicator.width, amount.width)
                compare(amount.down.indicator.x + amount.down.indicator.width, amount.up.indicator.x)
            }
            compare(amount.up.indicator.height, amount.height)
            amount.forceActiveFocus(Qt.TabFocusReason)
            tryVerify(() => amount.mapToItem(pane, 0, amount.height).y <= pane.height)
            mouseMove(amount.up.indicator, amount.up.indicator.width / 2, amount.height / 2)
            tryCompare(amount.up, "hovered", true)
            verify(amount.up.indicator.color.a > 0)
            mouseClick(amount.up.indicator, amount.up.indicator.width / 2, amount.height / 2)
            compare(amount.value, 1)
            mouseClick(amount.down.indicator, amount.down.indicator.width / 2, amount.height / 2)
            compare(amount.value, 0)
            const icon = other.icon.name
            other.icon.name = ""
            tryCompare(done, "_formPaint", null)
            compare(done.contentItem.opacity, 1)
            compare(combo.contentItem.opacity, 1)
            compare(title.opacity, 1)
            compare(heading.x, 0)
            verify(!heading.font.bold)
            compare(done.font.weight, Font.DemiBold)
            compare(combo.font.weight, field.font.weight)
            compare(title.font.weight, field.font.weight)
            compare(card.topInset, 0)
            compare(amount._formPaint, null)
            compare(field._formPaint, null)
            // 配色与卡片几何分别恢复，确认宿主原间距已经归还后再重新接管。
            tryCompare(body, "spacing", 21)
            other.icon.name = icon
            tryCompare(done.background, "color", paint.accent)
            tryCompare(done, "topPadding", formSize.buttonPaddingY)
            compare(body.spacing, formSize.columnSpacing)
            checkFooterPadding()
        }
        function test_rebuild() {
            if (!formSize.paint) skip("仅统一表单托管导航")
            done.forceActiveFocus(Qt.TabFocusReason)
            const icon = other.icon.name
            // 连续变更不等一轮事件，避免旧绑定在新代理接管后才归还属性。
            other.icon.name = ""
            other.icon.name = icon
            tryCompare(done, "_formPaint", formSize.paint)
            waitForPolish(form)
            compare(body.spacing, formSize.columnSpacing)
            compare(card.verticalPadding, 0)
            compare(done.topPadding, formSize.buttonPaddingY)
            verify(heading.font.bold)
            verify(done.activeFocus)
            checkFooterPadding()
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
