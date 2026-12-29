// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import org.kde.kirigamiaddons.formcard as Form

Form.FormCard {
    readonly property color fill: children[0].background.color
    readonly property real corner: children[0].background.radius
    readonly property real edge: children[0].background.border.width
    readonly property real paddingPerSide: row.verticalPadding
    readonly property alias action: row
    readonly property alias checkbox: choice
    readonly property alias overridden: custom

    Form.FormButtonDelegate { id: row; text: "设备"; icon.name: "folder-symbolic" }
    Form.FormCheckDelegate { id: choice; text: "通知" }
    Form.FormButtonDelegate {
        id: custom
        text: "自定项"
        horizontalPadding: 23
        verticalPadding: 9
        Layout.preferredHeight: 47
        background: Rectangle { color: "#135724" }
    }
}
