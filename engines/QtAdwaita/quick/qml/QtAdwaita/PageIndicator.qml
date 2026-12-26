// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.PageIndicator {
    palette.dark: enabled ? Adw.ink : Adw.disabled
}
