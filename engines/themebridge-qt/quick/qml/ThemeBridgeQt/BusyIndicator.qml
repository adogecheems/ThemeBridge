// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.BusyIndicator {
    palette.dark: enabled ? ThemeBridge.accent : ThemeBridge.disabled
}
