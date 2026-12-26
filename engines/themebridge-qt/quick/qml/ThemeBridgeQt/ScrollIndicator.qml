// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.ScrollIndicator {
    palette.mid: enabled ? ThemeBridge.text : ThemeBridge.disabled
}
