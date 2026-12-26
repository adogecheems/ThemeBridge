// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.ScrollIndicator {
    palette.mid: enabled ? Adw.text : Adw.disabled
}
