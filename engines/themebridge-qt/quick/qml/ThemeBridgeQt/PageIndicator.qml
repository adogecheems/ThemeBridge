// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.PageIndicator {
    palette.dark: enabled ? ThemeBridge.ink : ThemeBridge.disabled
}
