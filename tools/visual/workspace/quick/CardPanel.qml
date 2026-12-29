// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls

Loader {
    required property Item body
    source: workspaceKirigami ? "KCard.qml" : "QuickCard.qml"
    onLoaded: item.contentItem = body
}
