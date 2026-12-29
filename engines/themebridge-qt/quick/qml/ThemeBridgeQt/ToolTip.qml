// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import ThemeBridgeQt.Theme
import QtQuick.Controls.Basic as Basic

Basic.ToolTip {
    id: tip

    margins: ThemeBridge.mediumSpacing
    padding: ThemeBridge.mediumSpacing
    horizontalPadding: 10
    palette.toolTipBase: "#242426"
    palette.toolTipText: "#ffffff"
    background: Rectangle {
        radius: ThemeBridge.compactRadius
        color: tip.palette.toolTipBase
    }
}
