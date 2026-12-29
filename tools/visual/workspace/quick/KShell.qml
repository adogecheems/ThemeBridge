// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import org.kde.kirigami as K

K.AbstractApplicationWindow {
    id: root
    width: workspaceData.window.wide[0]
    height: workspaceData.window.wide[1]
    title: workspaceData.title
    visible: true
    readonly property QtObject platform: root.K.Theme.themeBridge ?? null
    readonly property string loadJson: JSON.stringify(Object.assign({}, view.quickLoad, {
        kirigamiLoaded: !!platform && K.Units.themeBridgeUnits === true
                        && platform.styleId === view.quickLoad.styleId
                        && platform.requestedTheme === view.quickLoad.requestedTheme
                        && platform.fallbackReason === view.quickLoad.fallbackReason,
        platformWindow: root.K.Theme.backgroundColor.toString(), spacing: K.Units.smallSpacing
    }))
    pageStack: Workspace { id: view; anchors.fill: parent }
}
