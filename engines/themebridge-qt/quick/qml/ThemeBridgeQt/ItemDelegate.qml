// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import QtQuick.Controls.impl
import QtQuick.Layouts
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

Basic.ItemDelegate {
    id: root
    leftInset: surface?.navigation ? ThemeBridge.navigationInset : ThemeBridge.nativeControls ? 0 : ThemeBridge.smallSpacing
    rightInset: leftInset
    topInset: surface?.navigation ? ThemeBridge.navigationGap / 2 : !ThemeBridge.nativeControls ? 1 : 0
    bottomInset: topInset
    readonly property bool hasGraphic: !!icon.name || !!icon.source.toString()
    horizontalPadding: surface?.navigation ? ThemeBridge.navigationPadding
                       + (hasGraphic ? ThemeBridge.navigationInset : ThemeBridge.navigationSpacing) : ThemeBridge.actionPadding
    verticalPadding: ThemeBridge.nativeControls && !surface?.navigation ? 2 : 7
    spacing: surface?.navigation ? ThemeBridge.navigationSpacing : ThemeBridge.actionSpacing
    icon.width: ThemeBridge.iconSize
    icon.height: ThemeBridge.iconSize
    // 导航判断读取 palette.window，待调色板初始化后再按选中行用途更新文字角色。
    property color _selectedInk: ThemeBridge.controlSelectedText
    Binding on _selectedInk {
        when: ThemeBridge.highContrast && root.background instanceof OptionRow
        delayed: true
        value: root.background?.navigation ? ThemeBridge.controlSelectedText : ThemeBridge.rowSelectedText
    }
    palette.text: !enabled ? ThemeBridge.disabled : highlighted || checked ? _selectedInk : ThemeBridge.controlText
    palette.highlightedText: enabled ? _selectedInk : ThemeBridge.disabled
    // 只识别成组的图文导航。单个展开按钮、混合表单和视图单元沿用原有委托。
    readonly property bool _navigationCandidate: (NavigationInput.profile.version === 1 || NavigationInput.profile.version === 2)
        && hasGraphic && !!text && (display === T.AbstractButton.TextBesideIcon
                                    || display === T.AbstractButton.TextUnderIcon)
        && (parent instanceof ColumnLayout || parent instanceof RowLayout)
    readonly property var _navigationGroup: {
        if (!_navigationCandidate)
            return []
        const rows = []
        for (const child of parent.children) {
            if (child instanceof T.ItemDelegate) {
                if (!child._navigationCandidate || child.display !== display)
                    return []
                rows.push(child)
            } else if (child instanceof T.Control || child instanceof Text) {
                return []
            }
        }
        return rows.length > 1 ? rows : []
    }

    readonly property bool _navigationTemplate: contentItem instanceof IconLabel
                                               && background instanceof OptionRow
    readonly property bool themeBridgeNavigationFallback: _navigationGroup.length > 0 && !_navigationTemplate
    onThemeBridgeNavigationFallbackChanged: {
        if (themeBridgeNavigationFallback)
            console.warn("ThemeBridge 导航模板已替换，整组沿用原有委托")
    }

    Loader {
        anchors.fill: parent
        active: root._navigationGroup.length > 0 && root._navigationGroup.every(item => item._navigationTemplate)
        sourceComponent: NavigationItem { control: root }
    }

    // 保留原内容项的尺寸、命中和无障碍名称。图标、富文本、裁切与自绘走原模板。
    Binding {
        when: cardLabel.item?.fits ?? false
        target: root.contentItem
        property: "opacity"
        value: 0
    }
    Loader {
        id: cardLabel
        anchors.fill: parent
        active: root._navigationTemplate && root.background.boxed && !root.hasGraphic
                && root.parent?.parent instanceof T.Frame && root.enabled && !!root.text
                && !root.text.includes("<") && !root.text.includes("&")
        sourceComponent: Item {
            id: cardText
            readonly property bool fits: body.themeBridgePaintedText
                                         && body.width <= root.availableWidth && body.height <= root.height
            NavigationText {
                id: body
                cardLabel: true
                visible: cardText.fits
                Accessible.ignored: true
                text: root.text
                font: root.font
                color: root.checked || root.highlighted ? root.palette.highlightedText : root.palette.text
                x: root.mirrored ? root.width - root.rightPadding - width : root.leftPadding
                y: Math.floor((root.height - height) / 2)
            }
        }
    }

    background: OptionRow {
        id: surface
        control: root
        selected: root.checked || root.highlighted
        implicitHeight: navigation ? ThemeBridge.navigationHeight
                        : root.ListView.view ? ThemeBridge.compactHeight
                        : ThemeBridge.nativeControls && root.hasGraphic ? actionHeight
                        : ThemeBridge.controlHeight + (ThemeBridge.nativeControls ? -8 : 2)
    }
}
