// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T
import ThemeBridgeQt.Theme

Rectangle {
    id: surface
    required property T.AbstractButton control
    property bool flat: false
    property bool primary: false
    property var form: null
    property bool selected: control.checked

    property bool clickedWhileFocused: false
    readonly property bool showFocus: (control.visualFocus && !clickedWhileFocused)
        || (control instanceof T.Button && control.activeFocus
            && (clickedWhileFocused || control.focusReason === Qt.MouseFocusReason)
            && control.Window.window && control.Window.window === ButtonFocus.window)
    readonly property bool tabFocus: control instanceof T.Button && control.visualFocus
        && (control.focusReason === Qt.TabFocusReason || control.focusReason === Qt.BacktabFocusReason)
    onTabFocusChanged: {
        clickedWhileFocused = false
        if (tabFocus)
            ButtonFocus.navigate(control.Window.window)
    }
    // 再次点击已聚焦的按钮时，Quick 可能保留上次的键盘焦点原因。
    PointHandler {
        parent: surface.control
        target: null
        enabled: surface.tabFocus
        acceptedButtons: Qt.LeftButton
        onActiveChanged: if (active) surface.clickedWhileFocused = true
    }

    readonly property bool compact: {
        if (control instanceof T.ToolButton || control instanceof T.MenuBarItem)
            return true
        for (let item = control.parent; item; item = item.parent)
            if (item instanceof T.ToolBar || item instanceof T.TabBar)
                return true
        return false
    }

    readonly property bool ordinary: !primary && !selected && !flat && !compact && !control.checkable
        && control instanceof T.Button && !(control instanceof T.RoundButton)
        && control.text.length > 0 && control.display !== T.AbstractButton.IconOnly

    Loader {
        active: surface.ordinary && surface.control.enabled
            && (ThemeBridge.lighting.gradient !== undefined || ThemeBridge.lighting.outerShadow !== undefined)
        anchors.fill: parent
        anchors.margins: {
            const layer = ThemeBridge.lighting.outerShadow
            return layer ? -layer.blur - Math.max(Math.abs(layer.x), Math.abs(layer.y)) : 0
        }
        sourceComponent: ControlLightItem {
            layers: ThemeBridge.lighting
            radius: surface.radius
            focusWidth: surface.border.width
            hovered: surface.control.hovered
            pressed: surface.control.down
        }
    }

    implicitHeight: compact ? ThemeBridge.compactHeight : ThemeBridge.controlHeight
    implicitWidth: compact ? ThemeBridge.compactHeight : ThemeBridge.controlHeight
    radius: form?.radius ?? (compact ? ThemeBridge.compactRadius : ThemeBridge.radius)
    color: {
        if (form && (primary || !selected)) {
            const base = primary ? form.accent : form.button
            const ink = primary ? form.onAccent : form.text
            const mix = !control.enabled ? 0 : control.down ? 2 : control.hovered ? 1 : 0
            return mix ? Qt.tint(base, Qt.alpha(ink, mix * (primary ? 0.10 : 0.08))) : base
        }
        if (primary) {
            if (!control.enabled)
                return ThemeBridge.highContrast ? ThemeBridge.primary : ThemeBridge.accent
            return control.down ? ThemeBridge.primaryPressed : control.hovered ? ThemeBridge.primaryHover : ThemeBridge.primary
        }
        if (control instanceof T.TabButton)
            return ThemeBridge.tabs.fill(selected, control.enabled && control.hovered, control.enabled && control.down)
        if (control instanceof T.MenuBarItem && selected && ThemeBridge.nativeControls && !ThemeBridge.highContrast)
            return ThemeBridge.tinted ? ThemeBridge.rows.fill(false, true, control.down)
                 : control.down ? ThemeBridge.pressed : ThemeBridge.hover
        if (selected || (ThemeBridge.layered && control.checkable && (control.hovered || control.down))) {
            const states = flat ? ThemeBridge.navigation : ThemeBridge.toggles
            return states.fill(selected, control.enabled && control.hovered, control.enabled && control.down)
        }
        if (!control.enabled)
            return flat ? "transparent" : ThemeBridge.button
        if (ordinary)
            return control.down ? ThemeBridge.pushButtonPressed : control.hovered ? ThemeBridge.pushButtonHover
                 : ThemeBridge.pushButton
        if (control.down)
            return flat ? ThemeBridge.pressed : ThemeBridge.buttonPressed
        if (control.hovered)
            return flat ? ThemeBridge.hover : ThemeBridge.buttonHover
        return flat ? "transparent" : ThemeBridge.button
    }
    opacity: control.enabled ? 1 : ThemeBridge.highContrast ? 0.4 : 0.5
    readonly property bool outlined: form ? form.stroke > 1 : ThemeBridge.highContrast
    border.width: showFocus && !(primary && ThemeBridge.nativeControls) ? ThemeBridge.focusWidth : outlined ? form?.stroke ?? 1 : 0
    // 内圈覆盖按钮当前底色，不能让半透明描边直接透出窗口底色。
    border.color: !showFocus ? form?.border ?? ThemeBridge.text
                  : selected && ThemeBridge.highContrast ? ThemeBridge.selectedText
                  : Qt.tint(color, ThemeBridge.focus)

    Rectangle {
        visible: parent.primary && parent.showFocus
        anchors.fill: parent
        anchors.margins: ThemeBridge.nativeControls ? -3 : 3
        radius: Math.max(0, parent.radius - anchors.margins)
        color: "transparent"
        border.width: ThemeBridge.focusWidth
        border.color: ThemeBridge.nativeControls ? ThemeBridge.focus : ThemeBridge.accentText
    }
    readonly property int transitionTime: ordinary ? ThemeBridge.buttonTransition : ThemeBridge.duration
    Behavior on color {
        enabled: surface.transitionTime > 0
        ColorAnimation {
            duration: surface.transitionTime
            easing.type: Easing.BezierSpline
            easing.bezierCurve: ThemeBridge.buttonEasing
        }
    }
}
