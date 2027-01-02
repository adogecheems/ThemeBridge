// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic

Basic.Slider {
    id: root
    property var _formPaint: null
    horizontalPadding: horizontal ? 2 : 7
    verticalPadding: horizontal ? 7 : 2

    handle: ScaleHandle {
        control: root
        form: root._formPaint
        horizontal: root.horizontal
        position: root.visualPosition
        pressed: root.pressed
        hovered: root.hovered
    }

    background: ScaleTrack {
        form: root._formPaint
        pressed: root.pressed
        control: root
        horizontal: root.horizontal
        start: root.vertical || root.mirrored ? 1 : 0
        end: root.visualPosition
        handleSize: root.horizontal ? root.implicitHandleWidth : root.implicitHandleHeight
    }
}
