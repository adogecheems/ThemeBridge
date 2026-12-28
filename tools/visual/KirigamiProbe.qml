// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls
import ThemeBridgeQt as Style
import ThemeBridgeQt.Theme
import org.kde.kirigami as K

// 共用 Quick 交互用例。窗口底色和选中行下的卡片由 Kirigami 提供。
ApplicationWindow {
    id: root
    color: root.K.Theme.backgroundColor
    readonly property Item platformCard: K.AbstractCard {
        // 搜索框和分栏没有卡片，仍挂到窗口以读取实际色板。
        parent: root.contentItem
        visible: parent !== root.contentItem
        anchors.fill: parent
        focusPolicy: Qt.NoFocus
        padding: K.Units.largeSpacing + K.Units.smallSpacing
    }

    Item {
        id: header
        K.Theme.inherit: false
        K.Theme.colorSet: K.Theme.Header
    }

    readonly property QtObject platformTheme: root.K.Theme.themeBridge ?? null
    // KF6 的小间距以 4 为起点，按内容区行高调整后仍须在 1 和大间距之间。
    readonly property int rowAdjustment: Math.trunc((ThemeBridge.controlHeight - ThemeBridge.compactHeight) / 2)
    readonly property int expectedPadding: K.Units.largeSpacing
        + Math.max(1, Math.min(K.Units.largeSpacing, 4 + rowAdjustment))
    readonly property bool platformLoaded: root instanceof Style.ApplicationWindow
        && !!platformTheme && K.Units.themeBridgeUnits === true
        && platformTheme.styleId === ThemeBridge.styleId
        && platformTheme.requestedTheme === ThemeBridge.requestedTheme
        && platformTheme.fallbackReason === ThemeBridge.fallbackReason
        && platformTheme.validationField === ThemeBridge.validationField
        && platformTheme.drawingStyle === ThemeBridge.drawingStyle
        && platformTheme.drawingFallbackReason === ThemeBridge.drawingFallbackReason
        && platformTheme.highContrast === ThemeBridge.highContrast
        && color === ThemeBridge.window && header.K.Theme.backgroundColor === ThemeBridge.bar
        && platformCard.background.color === ThemeBridge.card
        && platformCard.background.radius === ThemeBridge.cardRadius
        && platformCard.padding === expectedPadding

    readonly property var platform: ({
        loaded: platformLoaded, cardWidth: platformCard.visible ? platformCard.width : 0,
        window: color.toString(), header: header.K.Theme.backgroundColor.toString(),
        card: platformCard.background.color.toString(), radius: platformCard.background.radius,
        padding: platformCard.padding
    })
}
