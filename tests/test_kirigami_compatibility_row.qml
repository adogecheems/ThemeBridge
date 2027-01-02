// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import QtQuick.Layouts
import org.kde.kirigami as K

T.ItemDelegate {
    id: row
    property Item leading: null
    property Item trailing: null
    contentItem: RowLayout { }
    background: K.ShadowedRectangle {
        property T.Control control: row
        property real _colorOpacity: 0
        property real _topRadius: 4
        property real _bottomRadius: 4
        color: K.Theme.backgroundColor
    }
}
