// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import ThemeBridgeQt.Theme

// One cached texture per scale for all sliders and switches, including
// the software renderer. The provider paints the same gradient as Widgets.
Image {
    anchors.centerIn: parent
    z: -1
    width: ThemeBridge.indicatorSize + 12
    height: width
    sourceSize.width: Math.round(width * Screen.devicePixelRatio)
    sourceSize.height: Math.round(height * Screen.devicePixelRatio)
    source: visible ? "image://themebridgeqt/knob-shadow" : ""
}
