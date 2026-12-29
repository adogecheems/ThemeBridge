// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls

ApplicationWindow {
    width: workspaceData.window.wide[0]
    height: workspaceData.window.wide[1]
    title: workspaceData.title
    visible: true
    readonly property string loadJson: JSON.stringify(view.quickLoad)
    Workspace { id: view; anchors.fill: parent }
}
