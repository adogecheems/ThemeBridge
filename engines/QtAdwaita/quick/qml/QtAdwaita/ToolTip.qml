// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtAdwaita.Theme
import QtQuick.Controls.Basic as Basic

Basic.ToolTip {
    id: tip

    horizontalPadding: 10
    palette.toolTipBase: "#242426"
    palette.toolTipText: "#ffffff"
    background: Rectangle {
        radius: Adw.radius
        color: tip.palette.toolTipBase
    }
}
