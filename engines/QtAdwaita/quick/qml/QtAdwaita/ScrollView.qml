// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick.Controls.Basic as Basic
import QtQuick.Templates as T

Basic.ScrollView {
    id: root
    T.ScrollBar.vertical: ScrollBar {
        parent: root
        x: root.mirrored ? 0 : root.width - width
        y: root.topPadding
        height: root.availableHeight
        active: root.T.ScrollBar.horizontal?.active ?? false
    }
    T.ScrollBar.horizontal: ScrollBar {
        parent: root
        x: root.leftPadding
        y: root.height - height
        width: root.availableWidth
        active: root.T.ScrollBar.vertical?.active ?? false
    }
}
