// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.ToolSeparator {
    id: root
    padding: 7
    verticalPadding: padding
    palette.mid: ThemeBridge.border
    contentItem: Rectangle {
        readonly property int thickness: ThemeBridge.highContrast ? 2 : 1
        implicitWidth: root.vertical ? thickness : ThemeBridge.indicatorSize
        implicitHeight: root.vertical ? ThemeBridge.indicatorSize : thickness
        color: root.palette.mid
    }
}
