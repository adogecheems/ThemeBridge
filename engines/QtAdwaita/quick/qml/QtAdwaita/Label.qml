// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.Label {
    palette.windowText: enabled ? Adw.text : Adw.disabled
    palette.link: Adw.ink
}
