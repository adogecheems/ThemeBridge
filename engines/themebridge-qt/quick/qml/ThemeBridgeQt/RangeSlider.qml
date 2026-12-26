// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic

Basic.RangeSlider {
    id: root
    horizontalPadding: horizontal ? 2 : 7
    verticalPadding: horizontal ? 7 : 2

    first.handle: ScaleHandle {
        control: root
        horizontal: root.horizontal
        position: root.first.visualPosition
        pressed: root.first.pressed
        hovered: root.first.hovered
        focused: activeFocus
    }

    second.handle: ScaleHandle {
        control: root
        horizontal: root.horizontal
        position: root.second.visualPosition
        pressed: root.second.pressed
        hovered: root.second.hovered
        focused: activeFocus
    }

    background: ScaleTrack {
        pressed: root.first.pressed || root.second.pressed
        control: root
        horizontal: root.horizontal
        start: root.first.visualPosition
        end: root.second.visualPosition
        handleSize: root.horizontal ? root.first.implicitHandleWidth : root.first.implicitHandleHeight
    }
}
