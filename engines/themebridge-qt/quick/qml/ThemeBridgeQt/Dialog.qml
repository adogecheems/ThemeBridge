// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.Dialog {
    id: root
    padding: 18
    background: Popover { color: ThemeBridge.window }
    header: Label {
        text: root.title
        visible: text.length > 0 && root.popupType === Basic.Popup.Item
        elide: Text.ElideRight
        font.bold: true
        horizontalAlignment: Text.AlignHCenter
        padding: 16
        bottomPadding: 0
    }
    footer: DialogButtonBox { visible: count > 0 }
}
