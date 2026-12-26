// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic

Basic.Menu {
    padding: 5
    delegate: MenuItem {}
    background: Popover {
        implicitWidth: 200
        implicitHeight: 40
    }
}
