// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.ToolBar {
    id: root
    leftPadding: SafeArea.margins.left + 6
    rightPadding: SafeArea.margins.right + 6
    topPadding: SafeArea.margins.top + 6
    bottomPadding: SafeArea.margins.bottom + 6
    background: Rectangle {
        implicitHeight: Adw.barHeight
        color: Adw.bar
        Rectangle {
            width: parent.width
            height: 1
            y: root.position === Basic.ToolBar.Header ? parent.height - 1 : 0
            color: Adw.border
        }
    }
}
