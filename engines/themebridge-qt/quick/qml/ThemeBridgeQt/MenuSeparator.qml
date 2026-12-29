// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.MenuSeparator {
    horizontalPadding: ThemeBridge.largeSpacing
    verticalPadding: ThemeBridge.smallSpacing
    palette.mid: ThemeBridge.highContrast ? ThemeBridge.text : ThemeBridge.border
}
