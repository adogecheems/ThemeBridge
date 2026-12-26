// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.MenuSeparator {
    horizontalPadding: 8
    verticalPadding: 4
    palette.mid: ThemeBridge.highContrast ? ThemeBridge.text : ThemeBridge.border
}
