// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

Item {
    id: layout
    required property T.Page page
    readonly property var sizes: NavigationInput.layout
    readonly property T.DialogButtonBox footer: page.footer
    // 仅处理含页脚按钮组、滚动区、受管导航和成组字段的页面。
    // 卡片可以直接承载列布局，也可以由 Loader 按需创建。
    readonly property var forms: {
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
                            cards.push({card, rows, scroll})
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

    // 仅调节隐式尺寸和下界。保留控件自有内容、高字号和应用指定的额外高度。
    component ControlSize: Binding {
        required property var modelData
        target: modelData
        property: "implicitHeight"
        value: Math.max(layout.sizes.controlHeight, modelData.implicitContentHeight
                        + modelData.topPadding + modelData.bottomPadding)
    }

    Instantiator {
        model: layout.forms
        delegate: Item {
            id: group
            required property var modelData
            readonly property Item card: modelData.card
            Binding { target: group.card; property: "padding"; value: layout.sizes.actionPadding }
            Binding { target: group.card.contentItem; property: "spacing"; value: 0 }
            Instantiator {
                model: group.modelData.rows
                delegate: Item {
                    id: entry
                    required property var modelData
                    readonly property Item action: modelData
                    readonly property bool grouped: action instanceof RowLayout
                    Binding {
                        target: entry.action.Layout
                        property: "minimumHeight"
                        value: layout.sizes.actionHeight
                    }
                    Binding {
                        target: entry.action
                        property: "spacing"
                        value: layout.sizes.actionSpacing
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
                        value: 0
                    }
                    Instantiator {
                        model: entry.grouped ? entry.action.children.filter(item =>
                            item instanceof T.Button || item instanceof T.ComboBox
                            || item instanceof T.SpinBox || item instanceof T.TextField) : []
                        delegate: ControlSize {}
                    }
                }
            }
        }
    }

    readonly property bool managed: forms.length > 0
    Binding { target: layout.footer; property: "spacing"; when: layout.managed; value: layout.sizes.buttonSpacing }
    Binding { target: layout.footer; property: "padding"; when: layout.managed; value: layout.sizes.actionPadding }
    Instantiator {
        model: layout.managed ? layout.footer.contentChildren.filter(item => item instanceof T.Button) : []
        delegate: ControlSize {}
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
