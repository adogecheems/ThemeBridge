// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.ApplicationWindow {
    // Basic caches its default before the GNOME font is applied to the app.
    font: Application.font
    // Native Basic fallbacks and application content inherit this palette.
    palette.window: ThemeBridge.window
    palette.base: ThemeBridge.view
    palette.alternateBase: Qt.tint(ThemeBridge.view, Qt.rgba(ThemeBridge.text.r, ThemeBridge.text.g, ThemeBridge.text.b, 0.04))
    palette.windowText: ThemeBridge.text
    palette.text: ThemeBridge.text
    palette.placeholderText: ThemeBridge.muted
    palette.button: ThemeBridge.button
    palette.buttonText: ThemeBridge.text
    palette.highlight: ThemeBridge.primary
    palette.highlightedText: ThemeBridge.accentText
    palette.accent: ThemeBridge.accent
    palette.brightText: ThemeBridge.accentText
    palette.link: ThemeBridge.ink
    palette.mid: ThemeBridge.border
    palette.dark: ThemeBridge.workspace
    palette.light: ThemeBridge.base
    palette.disabled.windowText: ThemeBridge.disabled
    palette.disabled.buttonText: ThemeBridge.disabled
    palette.disabled.text: ThemeBridge.disabled
}
