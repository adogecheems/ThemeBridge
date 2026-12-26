// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic

Basic.Slider {
    id: root
    padding: 6

    handle: ScaleHandle {
        control: root
        horizontal: root.horizontal
        position: root.visualPosition
        pressed: root.pressed
        hovered: root.hovered
    }

    background: ScaleTrack {
        control: root
        horizontal: root.horizontal
        start: root.vertical || root.mirrored ? 1 : 0
        end: root.visualPosition
        handleSize: root.horizontal ? root.implicitHandleWidth : root.implicitHandleHeight
    }
}
