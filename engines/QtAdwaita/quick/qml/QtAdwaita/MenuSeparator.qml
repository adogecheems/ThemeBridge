// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.MenuSeparator {
    horizontalPadding: 8
    verticalPadding: 4
    palette.mid: Adw.highContrast ? Adw.text : Adw.border
}
