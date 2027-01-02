// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import org.kde.kirigami.platform as Platform
import org.kde.kirigami as K
import org.kde.kirigamiaddons.formcard as F

Item {
    readonly property var paths: Array.from(Qt.application.arguments).slice(-3)
    readonly property string fixture: paths[0]
    Loader { id: extra; source: parent.fixture }
    Loader { id: duplicate; source: parent.fixture }
    Loader { id: changedCard; source: parent.paths[1] }
    Loader { id: changedForm; source: parent.paths[2] }
    K.Card { id: card }
    K.Card {
        id: custom
        background: Rectangle { color: "#135724" }
    }
    F.FormCard {
        id: form
        F.FormButtonDelegate { id: row }
        F.FormCheckDelegate { id: check }
        F.FormButtonDelegate {
            id: customRow
            background: Rectangle { color: "#135724" }
        }
    }
    function hasSurface(item, original) {
        return Array.from(item.children).some(child => child.original === original)
    }
    Timer {
        interval: 100
        running: true
        onTriggered: {
            const background = form._background
            console.log("TB164", JSON.stringify({
                plugin: !!card.Platform.Theme.themeBridge,
                fixture: hasSurface(extra.item, extra.item.background),
                repeated: hasSurface(duplicate.item, duplicate.item.background),
                changedCard: hasSurface(changedCard.item, changedCard.item.background),
                opacity: changedCard.item.background.opacity,
                changedForm: hasSurface(changedForm.item._background, changedForm.item._background),
                nativeShadow: changedForm.item._background.shadow.size,
                nativeBorder: changedForm.item._borderWidth,
                originalColor: String(extra.item.background.color),
                card: hasSurface(card, card.background),
                form: hasSurface(background, background),
                row: hasSurface(row, row.background),
                check: hasSurface(check, check.background),
                custom: hasSurface(custom, custom.background) || hasSurface(customRow, customRow.background),
                customColor: String(customRow.background.color)
            }))
            Qt.quit()
        }
    }
}
