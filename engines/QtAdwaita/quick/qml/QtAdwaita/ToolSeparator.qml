// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.ToolSeparator {
    id: root
    padding: 7
    verticalPadding: padding
    palette.mid: Adw.border
    contentItem: Rectangle {
        readonly property int thickness: Adw.highContrast ? 2 : 1
        implicitWidth: root.vertical ? thickness : Adw.indicatorSize
        implicitHeight: root.vertical ? Adw.indicatorSize : thickness
        color: root.palette.mid
    }
}
