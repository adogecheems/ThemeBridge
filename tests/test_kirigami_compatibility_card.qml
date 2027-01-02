// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import org.kde.kirigami as K

T.Control {
    background: K.ShadowedRectangle {
        property bool clickFeedback: false
        property real borderWidth: 1
        color: K.Theme.backgroundColor
    }
}
