// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import org.kde.kirigami as K

Item {
    readonly property alias _background: frame.background
    readonly property real _borderWidth: 2
    T.Control {
        id: frame
        background: K.ShadowedRectangle {
            property bool rounded: true
            property real _shadowSize: 7
            shadow.size: _shadowSize
            color: K.Theme.backgroundColor
        }
    }
}
