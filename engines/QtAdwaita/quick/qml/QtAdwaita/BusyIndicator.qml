// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.BusyIndicator {
    palette.dark: enabled ? Adw.accent : Adw.disabled
}
