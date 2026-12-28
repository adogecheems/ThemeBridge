// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls
import ThemeBridgeQt.Theme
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
