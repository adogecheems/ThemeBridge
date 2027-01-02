// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

Item {
    id: layout
    required property T.Page page
    readonly property var sizes: NavigationInput.formLayout(NavigationInput.layout, page.font)
    readonly property bool unified: sizes.version === 2
    readonly property var paint: unified && managed ? sizes.paint ?? null : null
    readonly property T.DialogButtonBox footer: page.footer
    readonly property Item toolbar: page.header instanceof T.ToolBar ? page.header : null
    // 仅把工具条中独占一行的标签视为标题。按钮组或自定义布局由应用排列。
    readonly property Item heading: toolbar?.contentChildren[0] instanceof T.Label
                                    ? toolbar.contentChildren[0] : null
    readonly property bool hasHeading: !!paint && !!heading && toolbar.contentChildren.length === 1
    // 仅处理含页脚按钮组、滚动区、受管导航和成组字段的页面。
    // 卡片可以直接承载列布局，也可以由 Loader 按需创建。
    // 一轮导航变动中可能先移除再补回图标。同一批卡片沿用代理，
    // 避免旧代理延迟销毁时将控件恢复到应用原值，覆盖新代理。
    property var forms: []
    function syncForms() {
        const next = candidates
        if (forms.length === next.length && forms.every((form, index) => {
            const other = next[index]
            return form.card === other.card && form.column === other.column
                && form.split === other.split && form.scroll === other.scroll
                && form.rows.length === other.rows.length
                && form.rows.every((row, i) => row === other.rows[i])
        })) return
        forms = next
    }
    onCandidatesChanged: Qt.callLater(syncForms)
    readonly property var candidates: {
        const cards = []
        const views = page.contentItem.children.filter(item => item instanceof RowLayout)
        for (const split of views) {
            for (const scroll of split.children) {
                if (!(scroll instanceof T.ScrollView)) continue
                for (const column of scroll.contentChildren) {
                    if (!(column instanceof ColumnLayout)) continue
                    if (!column.children.some(item => item instanceof RowLayout
                              && item.children.some(entry => entry._navigationGroup?.length > 1
                                   && entry._navigationGroup.every(row => row._navigationTemplate))))
                        continue
                    for (const child of column.children) {
                        const card = child instanceof Loader ? child.item : child
                        if (!(card instanceof T.Control) || !(card.contentItem instanceof ColumnLayout))
                            continue
                        const rows = card.contentItem.children.filter(isAction)
                        if (rows.length)
                            cards.push({card, rows, scroll, column, split})
                    }
                }
            }
        }
        return cards
    }

    function isAction(item: Item): bool {
        if (item instanceof T.CheckBox || item instanceof T.Switch)
            return true
        return item instanceof RowLayout && item.children.some(child => child instanceof T.Label)
            && item.children.some(child => child instanceof T.Control && !(child instanceof T.Label))
    }

    component FormTitle: FormText {
        readonly property var label: original
        // 标题可能隔着容器嵌在卡片中。上一层布局负责测量，文字放到布局的同级。
        parent: label?.parent?.parent ?? null
        caption: label?.text ?? ""
        face: label?.font ?? layout.page.font
        ink: label?.color ?? "transparent"
        managed: !!layout.paint && !!label && label instanceof T.Label && label.style === Text.Normal
                 && label.wrapMode === Text.NoWrap && label.lineCount === 1
                 && label.textFormat !== Text.RichText && label.textFormat !== Text.MarkdownText
        startX: label ? label.parent.x + label.x + label.leftPadding : 0
        startY: label ? label.parent.y + label.y + label.topPadding : 0
        alignment: label?.effectiveHorizontalAlignment ?? Text.AlignLeft
        availableWidth: label ? label.width - label.leftPadding - label.rightPadding : 0
        availableHeight: label ? label.height - label.topPadding - label.bottomPadding : 0
    }

    // 仅调节隐式尺寸和下界。保留控件自有内容、高字号和应用指定的额外高度。
    component ControlSize: Item {
        id: sizing
        required property var modelData
        readonly property Item control: modelData
        property bool attached: true
        property bool footerButton: false
        readonly property bool button: attached && layout.unified && control instanceof T.Button
        readonly property bool field: layout.unified && control instanceof T.TextField
        readonly property bool choice: layout.unified && (control instanceof T.RadioButton
                                                          || control instanceof T.CheckBox)
        readonly property bool suffix: layout.unified && (control instanceof T.ComboBox
                                                           || control instanceof T.SpinBox)
        Binding {
            target: sizing.control
            when: sizing.attached && !!layout.paint && "_formPaint" in sizing.control
            property: "_formPaint"
            value: layout.paint
        }
        Binding {
            target: sizing.control
            property: "implicitHeight"
            when: sizing.attached && !sizing.footerButton
            value: Math.max(layout.sizes.controlHeight,
                            (sizing.field ? sizing.control.contentHeight : sizing.control.implicitContentHeight)
                            + sizing.control.topPadding + sizing.control.bottomPadding)
        }
        Binding {
            target: sizing.control
            when: sizing.suffix
            property: "implicitWidth"
            value: Math.max(sizing.control instanceof T.ComboBox ? layout.sizes.comboWidth : layout.sizes.spinWidth,
                            sizing.control.implicitBackgroundWidth, sizing.control.implicitContentWidth
                            + sizing.control.leftPadding + sizing.control.rightPadding)
        }
        Binding {
            target: sizing.control
            when: sizing.button || sizing.field || sizing.choice
            property: "topPadding"
            value: layout.sizes.buttonPaddingY
        }
        Binding {
            target: sizing.control
            when: sizing.button || sizing.field || sizing.choice
            property: "bottomPadding"
            value: layout.sizes.buttonPaddingY
        }
        Binding {
            target: sizing.control
            when: sizing.button || sizing.choice
            property: "horizontalPadding"
            value: sizing.choice ? 0 : layout.sizes.buttonPadding
        }
        Binding {
            target: sizing.control
            when: sizing.button
            property: "implicitWidth"
            value: Math.max(sizing.control.implicitBackgroundWidth,
                            Math.ceil(sizing.control.implicitContentWidth)
                            + sizing.control.leftPadding + sizing.control.rightPadding)
        }
    }

    Instantiator {
        model: layout.forms
        delegate: Item {
            id: group
            required property var modelData
            readonly property Item card: modelData.card
            readonly property Item title: card.contentItem.children[0]
            readonly property bool titled: !!layout.paint && title instanceof T.Label
            FormTitle { original: group.titled ? group.title : null }
            // 同一张卡片中的标题占用自然高度，只将背景退到标题下方。
            Binding {
                target: group.card
                when: !!layout.paint
                property: "background"
                value: Rectangle {
                    color: layout.paint?.card ?? "transparent"
                    radius: layout.paint?.cardRadius ?? 0
                    border.color: layout.paint?.border ?? "transparent"
                    border.width: layout.paint?.stroke ?? 0
                }
            }
            Binding {
                target: group.card
                when: group.titled
                property: "topInset"
                value: group.title.height
            }
            Binding {
                target: group.title?.Layout ?? null
                when: group.titled
                property: "leftMargin"
                value: -layout.sizes.actionPadding
            }
            Binding {
                target: group.title?.Layout ?? null
                when: group.titled
                property: "rightMargin"
                value: -layout.sizes.actionPadding
            }
            Binding {
                target: group.title
                when: group.titled
                property: "font.weight"
                value: ThemeBridge.formStrongWeight
            }
            Binding {
                target: group.modelData.column
                when: layout.unified
                property: "spacing"
                value: layout.sizes.columnSpacing
            }
            Binding { target: group.card; property: "padding"; value: layout.sizes.actionPadding }
            Binding { target: group.card; property: "verticalPadding"; when: layout.unified; value: 0 }
            Binding {
                target: group.title?.Layout ?? null
                when: layout.unified && group.title instanceof T.Label
                property: "minimumHeight"
                value: layout.sizes.groupTitleHeight
            }
            Binding {
                target: group.title
                when: layout.unified && group.title instanceof T.Label
                property: "verticalAlignment"
                value: Text.AlignVCenter
            }
            Binding { target: group.card.contentItem; property: "spacing"; value: 0 }
            Instantiator {
                model: group.modelData.rows
                delegate: Item {
                    id: entry
                    required property var modelData
                    readonly property Item action: modelData
                    readonly property bool grouped: action instanceof RowLayout
                    readonly property bool fullRow: layout.unified && !grouped
                    Binding {
                        target: entry.action
                        when: !!layout.paint && !entry.grouped && entry.action instanceof T.CheckBox
                              && "_formPaint" in entry.action
                        property: "_formPaint"
                        value: layout.paint
                    }
                    Binding {
                        target: entry.action
                        when: !!layout.paint && !entry.grouped && entry.action instanceof T.CheckBox
                        property: "spacing"
                        value: layout.sizes.buttonSpacing
                    }
                    readonly property bool suffixGroup: layout.unified && grouped && action.children.length > 2
                        && action.children[0] instanceof T.Label
                    // 只收窄原生轮廓放得下的单行滑块读数。应用给定的布局约束优先。
                    readonly property T.Label suffix: {
                        if (!suffixGroup) return null
                        const children = action.children
                        const slider = children[children.length - 2]
                        const value = children[children.length - 1]
                        return slider instanceof T.Slider && slider.horizontal && value instanceof T.Label
                               ? value : null
                    }
                    Loader {
                        active: !!entry.suffix
                        sourceComponent: Item {
                            id: reading
                            readonly property T.Label label: entry.suffix
                            property bool automatic: false
                            Component.onCompleted: automatic = !!label && label.Layout.preferredWidth < 0
                            readonly property real advance: automatic && label && label.wrapMode === Text.NoWrap
                                && label.effectiveHorizontalAlignment === Text.AlignLeft
                                && label.elide === Text.ElideNone && !label.text.includes("<")
                                ? NavigationInput.suffixWidth(label.text, label.font) : -1
                            Binding {
                                target: reading.label?.Layout ?? null
                                when: !!reading.label && reading.advance > 0
                                    && reading.advance + reading.label.leftPadding
                                       + reading.label.rightPadding < reading.label.implicitWidth
                                property: "preferredWidth"
                                value: reading.advance + (reading.label?.leftPadding ?? 0)
                                       + (reading.label?.rightPadding ?? 0)
                            }
                        }
                    }
                    // 可独立点击的行占满整张卡片，内容仍与后续表单标题对齐。
                    Binding {
                        target: entry.action.Layout
                        when: entry.fullRow
                        property: "leftMargin"
                        value: -layout.sizes.actionPadding
                    }
                    Binding {
                        target: entry.action.Layout
                        when: entry.fullRow
                        property: "rightMargin"
                        value: -layout.sizes.actionPadding
                    }
                    // 显式使用起始边对齐，让布局镜像能将短字段名切换到右侧。
                    Binding {
                        target: entry.grouped ? entry.action.children[0] : null
                        when: !!layout.paint && target instanceof T.Label && target.Layout.fillWidth
                        property: "horizontalAlignment"
                        value: Text.AlignLeft
                    }
                    // 扁平行布局中，先分隔标题和控件组，再使用组内间距。
                    Binding {
                        target: entry.grouped ? entry.action.children[0]?.Layout ?? null : null
                        when: entry.suffixGroup
                        property: "rightMargin"
                        value: layout.sizes.actionSpacing - layout.sizes.buttonSpacing
                    }
                    Binding {
                        target: entry.action.Layout
                        property: "minimumHeight"
                        value: layout.sizes.actionHeight
                    }
                    Binding {
                        target: entry.action
                        property: "spacing"
                        value: entry.suffixGroup ? layout.sizes.buttonSpacing : layout.sizes.actionSpacing
                    }
                    Binding {
                        target: entry.action.Layout
                        when: !entry.grouped
                        property: "fillWidth"
                        value: true
                    }
                    Binding {
                        target: entry.action
                        when: !entry.grouped
                        property: "horizontalPadding"
                        value: entry.fullRow ? layout.sizes.actionPadding : 0
                    }
                    Instantiator {
                        model: entry.grouped ? entry.action.children.filter(item =>
                            item instanceof T.Button || item instanceof T.ComboBox
                            || item instanceof T.SpinBox || item instanceof T.TextField
                            || (layout.unified && (item instanceof T.RadioButton || item instanceof T.CheckBox
                                || (item instanceof T.Slider && item.horizontal)))) : []
                        delegate: ControlSize {}
                    }
                }
            }
        }
    }

    readonly property bool managed: forms.length > 0
    // 只接管和受管表单同级的分栏导航，其他常规面板保留原有层次。
    Instantiator {
        model: {
            if (!layout.paint) return []
            const layers = [layout.page]
            if (layout.toolbar) layers.push(layout.toolbar)
            for (const split of new Set(layout.forms.map(form => form.split))) {
                for (const pane of split.children) {
                    if (pane instanceof T.Pane && pane.contentItem instanceof ColumnLayout
                        && pane.contentItem.children.some(child => child._navigationGroup?.length > 1
                            && child._navigationGroup.every(entry => entry._navigationTemplate)))
                        layers.push(pane)
                }
            }
            return layers
        }
        delegate: Binding {
            required property var modelData
            target: modelData
            property: "background"
            value: Rectangle { color: layout.paint?.window ?? "transparent" }
        }
    }
    Binding {
        target: layout.page
        when: !!layout.paint
        property: "palette.windowText"
        value: layout.paint?.text
    }
    Binding {
        target: layout.footer
        when: !!layout.paint
        property: "background"
        value: Rectangle {
            color: layout.paint?.card ?? "transparent"
            Rectangle {
                width: parent.width
                height: layout.paint?.stroke ?? 0
                color: layout.paint?.border ?? "transparent"
            }
        }
    }
    Binding {
        target: layout.forms[0]?.split ?? null
        when: layout.unified && layout.managed
        property: "spacing"
        value: layout.sizes.columnSpacing
    }
    Binding {
        target: layout.toolbar
        when: layout.unified && layout.managed && !!layout.toolbar
        property: "implicitHeight"
        value: Math.max(layout.sizes.barHeight, layout.toolbar?.implicitContentHeight
                        + layout.toolbar?.topPadding + layout.toolbar?.bottomPadding)
    }
    Binding {
        target: layout.heading
        when: layout.hasHeading
        property: "x"
        value: layout.hasHeading ? Math.round((layout.toolbar.availableWidth - layout.heading.width) / 2) : 0
    }
    Binding {
        target: layout.heading
        when: layout.hasHeading
        property: "y"
        value: layout.hasHeading ? Math.round((layout.toolbar.availableHeight - layout.heading.height) / 2) : 0
    }
    FormTitle { original: layout.hasHeading ? layout.heading : null }
    Binding { target: layout.heading; when: layout.hasHeading; property: "font.weight"; value: ThemeBridge.formStrongWeight }
    Binding {
        target: layout.heading
        when: layout.hasHeading && layout.heading.enabled
        property: "palette.windowText"
        value: layout.paint?.text
    }
    Binding { target: layout.heading; when: layout.hasHeading; property: "horizontalAlignment"; value: Text.AlignHCenter }
    Binding { target: layout.heading; when: layout.hasHeading; property: "verticalAlignment"; value: Text.AlignVCenter }
    Binding { target: layout.footer; property: "spacing"; when: layout.managed; value: layout.sizes.buttonSpacing }
    Binding { target: layout.footer; property: "padding"; when: layout.managed; value: layout.sizes.actionPadding }
    // 只读可见按钮的隐式请求。盒子缓存的内容高度可能滞后，实际高度也不能回流。
    readonly property var footerButtons: managed ? footer.contentChildren.filter(item => item instanceof T.Button) : []
    readonly property real footerHeight: footerButtons.reduce(
        (height, button) => button.visible ? Math.max(height, button.implicitHeight) : height, sizes.controlHeight ?? 0)
    Binding {
        target: layout.footer
        property: "implicitHeight"
        when: layout.managed && layout.unified
        value: layout.footerHeight + layout.footer.topPadding + layout.footer.bottomPadding
    }
    // 按钮盒按内容高度居中列表，让内部列表和外框使用相同的高度请求。
    Binding {
        target: layout.footer
        property: "contentHeight"
        when: layout.managed && layout.unified
        value: layout.footerHeight
    }
    Instantiator {
        id: footerControls
        model: []
        // 代理实际销毁前先撤回配色和内距，防止新代理保存上轮覆盖值。
        onObjectRemoved: (index, object) => object.attached = false
        delegate: ControlSize {
            id: footerSize
            footerButton: layout.unified
            Binding {
                target: footerSize.control
                when: footerSize.attached && footerSize.footerButton
                property: "height"
                delayed: true
                value: layout.footerHeight
            }
        }
    }
    // 盒子先处理成员变化，再安装新代理，避免旧高度在恢复时覆盖新的布局。
    function syncFooter() {
        footerControls.model = footerButtons
    }
    onFooterButtonsChanged: {
        footerControls.model = []
        Qt.callLater(syncFooter)
    }

    // 新增行高后，焦点移动与窗口缩窄均需使正在编辑的整行滚到可见区域。
    function reveal() {
        const focus = page.Window.window?.activeFocusItem
        if (!focus) return
        for (const form of forms) {
            let action = focus
            while (action && !form.rows.includes(action)) action = action.parent
            if (!action) continue
            const view = form.scroll.contentItem
            if (!(view instanceof Flickable)) return
            const top = action.mapToItem(view.contentItem, 0, 0).y
            const bottom = top + action.height
            const y = Math.min(top, Math.max(view.contentY, bottom - view.height))
            view.contentY = Math.max(0, Math.min(y, view.contentHeight - view.height))
            return
        }
    }
    Connections {
        target: layout.page.Window.window
        function onActiveFocusItemChanged() { Qt.callLater(layout.reveal) }
    }
    Connections {
        target: layout.page
        function onHeightChanged() { Qt.callLater(layout.reveal) }
        function onWidthChanged() { Qt.callLater(layout.reveal) }
    }
}
