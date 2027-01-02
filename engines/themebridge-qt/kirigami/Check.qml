// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls
import QtQuick.Templates as T
import ThemeBridgeQt.Theme
import org.kde.kirigami as Kirigami
import org.kde.kirigami.platform as K

ApplicationWindow {
    id: root
    visible: true
    width: 1150
    height: 440
    readonly property var args: Qt.application.arguments
    readonly property var styles: args[args.indexOf("--") + 1].split(",")
    readonly property bool contrast: args.includes("--contrast")
    property int step: 0

    Frame { id: frame }
    Kirigami.AbstractCard {
        id: customCard
        background: Rectangle { color: "#684456"; radius: 7; border.width: 3; border.color: "#ccaacc" }
    }
    Kirigami.AbstractCard {
        id: wideCard
        Component.onCompleted: background.borderWidth = 4
    }
    Pane {
        id: sidebar
        width: 250
        height: 180
        padding: 0
        ItemDelegate { id: navigation; text: "收藏"; icon.name: "folder-symbolic" }
    }
    // Kirigami 抽屉仅通过背景提供侧栏色，内部列表保留普通窗口色板。
    T.Pane {
        width: 250
        height: 180
        background: Rectangle { color: ThemeBridge.sidebar }
        contentItem: ScrollView {
            id: drawerList
            ListView {}
        }
    }
    ItemDelegate { id: action; text: "文件夹"; icon.name: "folder-symbolic" }
    CheckDelegate { id: choice; text: "显示通知" }
    Button { id: button; text: "确定" }
    ToolBar { id: toolbar; ToolButton { icon.name: "folder-symbolic" } }
    GroupBox { id: group; title: "外观" }
    Dialog { id: dialog }

    Item {
        id: header
        K.Theme.inherit: false
        K.Theme.colorSet: K.Theme.Header
        Item { id: inherited }
    }
    Item {
        id: custom
        K.Theme.inherit: false
        K.Theme.colorSet: K.Theme.View
        K.Theme.backgroundColor: "#123456"
        K.Theme.textColor: "#fedcba"
    }
    Item {
        id: disabled
        enabled: false
        K.Theme.inherit: false
    }
    Loader {
        id: card
        width: 640
        source: args.includes("--formcard") ? "CheckForm.qml" : ""
    }

    function check(ok, label) {
        if (!ok)
            throw new Error(label)
    }

    function verify() {
        const source = root.K.Theme.themeBridge
        check(source && K.Units.themeBridgeUnits, "未加载平台主题或尺寸")
        const expected = contrast ? "standard" : styles[step]
        if (source.styleId !== expected || ThemeBridge.styleId !== expected)
            return
        check(source.dark === args.includes("prefer-dark"), "明暗")
        check(source.fallbackReason === (contrast ? "high-contrast" : ""), "回退原因")
        check(root.K.Theme.backgroundColor === ThemeBridge.window, "窗口底色")
        check(header.K.Theme.backgroundColor === ThemeBridge.bar, "标题栏")
        check(inherited.K.Theme.backgroundColor === ThemeBridge.bar, "继承")
        check(disabled.K.Theme.textColor === ThemeBridge.disabled, "禁用文字")
        check(K.Units.cornerRadius === frame.background.radius, "圆角")
        check(Qt.colorEqual(customCard.background.color, "#684456") && customCard.background.radius === 7
              && customCard.background.border.width === 3 && customCard.background.opacity === 1, "自绘卡片")
        check(wideCard.background.border.width === 4 && wideCard.background.opacity === 1, "应用自定卡片边线")
        const actionHeight = expected === "soft" ? 60 : 54
        check(navigation.height === 38 && navigation.background.height === 36
              && navigation.leftPadding === 20 && navigation.spacing === 8, "导航项")
        if (contrast) {
            check(navigation.palette.highlightedText === ThemeBridge.controlSelectedText, "导航选中文字")
            check(action.palette.highlightedText === ThemeBridge.rowSelectedText, "卡片行选中文字")
        }
        check(drawerList.background.color.a === 0, "抽屉列表延续侧栏底色")
        check(action.height === actionHeight && choice.height === actionHeight
              && action.leftPadding === 14 && action.spacing === 12, "图文行")
        check(button.horizontalPadding === 17 && button.spacing === 6, "按钮边距")
        check(toolbar.height === 46 && toolbar.leftPadding === 6, "工具栏")
        check(group.padding === 12 && dialog.padding === 24, "容器边距")
        const padding = K.Units.smallSpacing + K.Units.largeSpacing
        check(padding === (expected === "soft" ? 15 : 12), "间距")
        check(K.Units.smallSpacing <= K.Units.mediumSpacing && K.Units.mediumSpacing <= K.Units.largeSpacing, "间距顺序")
        check([K.Units.veryShortDuration, K.Units.shortDuration, K.Units.longDuration,
               K.Units.veryLongDuration].every(t => t === 0), "关闭动画")
        check(Qt.colorEqual(custom.K.Theme.backgroundColor, "#123456")
              && Qt.colorEqual(custom.K.Theme.textColor, "#fedcba"), "应用自定颜色")
        if (card.source.toString()) {
            check(card.status === Loader.Ready, "加载表单卡片")
            check(card.item.fill === frame.background.color, "卡片颜色")
            check(card.item.corner === frame.background.radius, "卡片圆角")
            check(card.item.paddingPerSide === padding, "表单行间距")
            check(card.item.edge === (contrast ? 1 : 0), "表单边线")
            check(card.item.action.height === actionHeight && card.item.checkbox.height === actionHeight,
                  "表单行高")
            check(card.item.action.horizontalPadding === 14 && card.item.checkbox.horizontalPadding === 14,
                  "表单行左右间距")
            const overridden = card.item.overridden
            check(overridden.horizontalPadding === 23 && overridden.verticalPadding === 9
                  && overridden.height === 47 && Qt.colorEqual(overridden.background.color, "#135724"),
                  "应用自定表单布局")
        }
        if (step + 1 === styles.length) {
            custom.K.Theme.colorSet = K.Theme.Button
            check(Qt.colorEqual(custom.K.Theme.backgroundColor, "#123456"), "更换颜色组后自定底色")
            custom.K.Theme.colorSet = K.Theme.View
            custom.K.Theme.backgroundColor = "transparent"
            check(Qt.colorEqual(custom.K.Theme.backgroundColor, "transparent"), "应用自定透明底色")
            custom.K.Theme.backgroundColor = undefined
            check(custom.K.Theme.backgroundColor === frame.background.color, "重置透明底色")
            custom.K.Theme.textColor = undefined
            check(custom.K.Theme.backgroundColor === frame.background.color
                  && custom.K.Theme.textColor === ThemeBridge.text, "重置自定颜色")
        }
        console.info("通过", styles[step], "实际", source.styleId, "窗口", root.K.Theme.backgroundColor,
                     "标题栏", header.K.Theme.backgroundColor, "卡片", frame.background.color,
                     "圆角", K.Units.cornerRadius, "内边距", padding)
        if (++step === styles.length)
            Qt.quit()
    }

    Timer {
        interval: 100
        running: true
        repeat: true
        onTriggered: {
            try {
                root.verify()
            } catch (error) {
                console.error(error)
                Qt.exit(1)
            }
        }
    }
}
