// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick
import org.kde.kirigami as Kirigami
import ThemeBridgeQt as Style
import ThemeBridgeQt.Theme

Reading {
    id: window
    title: "Kirigami 主题预览"

    heading: Kirigami.Heading {
        level: 2
        text: "阅读清单"
        font.pointSize: Math.round(window.em * 1.2) * 72 / 96
        font.letterSpacing: window.em * 1.2 - Math.round(window.em * 1.2)
        font.weight: Font.Bold
        color: ThemeBridge.controlText
        verticalAlignment: Text.AlignVCenter
    }

    function preparePreview(): bool {
        const theme = listCard.Kirigami.Theme
        // 平台主题和尺寸可以分别回退，任一缺失都不能用普通 Quick 窗口代替。
        if (!(listCard instanceof Style.Frame) || !theme.themeBridge || Kirigami.Units.themeBridgeUnits !== true) {
            console.error("未加载 Kirigami 预览所需的主题和尺寸，请检查 Qt 和 Kirigami 插件。")
            return false
        }
        theme.inherit = false
        theme.colorSet = Kirigami.Theme.View
        listCard.background.color = Qt.binding(() => theme.backgroundColor)
        listCard.background.radius = Qt.binding(() => Kirigami.Units.cornerRadius)
        return true
    }
}
