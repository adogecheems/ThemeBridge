// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import org.kde.kirigamiaddons.formcard as Form

Form.FormCard {
    readonly property color fill: children[0].background.color
    readonly property real corner: children[0].background.radius
    readonly property real paddingPerSide: row.verticalPadding

    Form.FormButtonDelegate { id: row; text: "设备" }
}
