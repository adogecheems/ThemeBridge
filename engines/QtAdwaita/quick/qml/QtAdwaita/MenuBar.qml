// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.MenuBar {
    spacing: 2
    delegate: MenuBarItem {}
    background: Rectangle { color: Adw.bar }
}
