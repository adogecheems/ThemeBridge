// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.Label {
    palette.windowText: enabled ? ThemeBridge.controlText : ThemeBridge.disabled
    palette.link: ThemeBridge.ink
}
